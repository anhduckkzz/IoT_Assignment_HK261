"""CP12 stale simulator/broker-connected regression. No key/network/LLM."""
import asyncio
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.mqtt_manager import MQTTManager
from domain.devices.device_executor import DeviceExecutor
from assistant import Assistant
from api_server import runtime_state
from dashboard_api import current_point_payload
from telemetry.freshness import assess
from services.ai_result_publisher import AiResultPublisher
from test_hear import ScriptedLLM, tool_call, text_reply


def fixture(age=0, connected=True):
    m = MQTTManager()
    m.client = SimpleNamespace(is_connected=lambda: connected)
    m.latest_sensor_data = {'last_seen_at': (datetime.now(UTC)-timedelta(seconds=age)).isoformat(),
        'sensors': {'dht20': {'temperature': 39, 'humidity': 20}, 'light': {'value': 5}},
        'devices': {'mini_fan': {'status': True}}, 'network': {'wifi_connected': True}}
    return m


class FreshnessTests(unittest.TestCase):
    def test_partial_current_packet_cannot_turn_old_temperature_into_current(self):
        m = fixture()
        m.latest_sensor_data['sensors']['dht20']['temperature'] = None
        llm = ScriptedLLM(tool_call('get_history', {'minutes':10}), text_reply('Nhiệt độ hiện tại39 độ.'))
        result = asyncio.run(Assistant(m, DeviceExecutor(m), http_post=llm).handle('nhiệt độ hiện tại'))
        self.assertNotIn('39', result['text'])
        self.assertIn('Chưa có dữ liệu mới', result['text'])

    def test_invalid_metadata_and_nonfinite_packets_do_not_renew_or_erase(self):
        m = fixture(300)
        m.history.append(m.latest_sensor_data)
        old_seen = m.latest_sensor_data['last_seen_at']
        m.on_disconnect(m.client, None, 1)
        packets = [{}, [], {'unrelated':'x'}, {'temperature':None,'humidity':None,'light':None},
                   {'temperature':'NaN','humidity':'Infinity'}, {'temperature':float('inf')},
                   {'fw_state':'DOWNLOADING'}]
        for packet in packets:
            with self.subTest(packet=packet):
                m.on_message(m.client, None, SimpleNamespace(topic='v1/devices/me/telemetry', payload=json.dumps(packet).encode()))
                self.assertEqual(m.latest_sensor_data['last_seen_at'], old_seen)
                self.assertTrue(m._require_telemetry_after_disconnect)
                self.assertFalse(m.get_sensor_snapshot()['freshness']['data_fresh'])
                self.assertEqual(m.history.latest()['sensors']['dht20']['temperature'], 39)
        self.assertEqual(m.latest_metadata['values']['fw_state'], 'DOWNLOADING')

    def test_partial_valid_sample_finite_values_only(self):
        m = fixture(300)
        m.on_message(m.client, None, SimpleNamespace(topic='v1/devices/me/telemetry',
            payload=b'{"temperature":"NaN","humidity":60,"light":"Infinity"}'))
        snapshot = m.get_sensor_snapshot()
        self.assertTrue(snapshot['freshness']['data_fresh'])
        self.assertIsNone(snapshot['sensors']['dht20']['temperature'])
        self.assertEqual(snapshot['sensors']['dht20']['humidity'], 60)
        self.assertIsNone(snapshot['sensors']['light']['value'])

    def test_history_tool_cannot_bypass_stale_current_intent_guard(self):
        m = fixture(300)
        m.history.append(m.latest_sensor_data)
        llm = ScriptedLLM(tool_call('get_history', {'minutes':10}), text_reply('Nhiệt độ hiện tại39 độ.'))
        result = asyncio.run(Assistant(m, DeviceExecutor(m), http_post=llm).handle('nhiệt độ hiện tại'))
        self.assertNotIn('39', result['text'])
        self.assertIn('Chưa có dữ liệu mới', result['text'])

    def test_explicit_history_query_remains_available_when_stale(self):
        m = fixture(300)
        m.history.append(m.latest_sensor_data)
        llm = ScriptedLLM(tool_call('get_history', {'minutes':10}), text_reply('Lịch sử10 phút:39 độ.'))
        result = asyncio.run(Assistant(m, DeviceExecutor(m), http_post=llm).handle('lịch sử nhiệt độ10 phút qua'))
        self.assertIn('39', result['text'])
        self.assertIn('Lịch sử', result['text'])

    def test_SSE_emits_attribute_expiry_with_same_history_point(self):
        import dashboard_api
        m = fixture()
        m._device_seen['mini_fan'] = datetime.now(UTC).isoformat()
        m.history.append(m.latest_sensor_data)
        chunks = []
        class Response:
            def __init__(self, **kwargs): pass
            async def prepare(self, request): pass
            async def write(self, chunk): chunks.append(chunk)
        ticks = 0
        async def tick(_):
            nonlocal ticks
            ticks += 1
            if ticks == 1:
                m._device_seen['mini_fan'] = (datetime.now(UTC)-timedelta(minutes=2)).isoformat()
            else:
                raise asyncio.CancelledError()
        with patch.object(dashboard_api.web, 'StreamResponse', Response), patch.object(dashboard_api.asyncio, 'sleep', tick):
            asyncio.run(dashboard_api.handle_sensors_stream(SimpleNamespace(app={'mqtt':m})))
        events = [json.loads(chunk.decode().split('data: ',1)[1]) for chunk in chunks if b'event: telemetry' in chunk]
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]['id'], events[1]['id'])
        self.assertTrue(events[1]['freshness']['data_fresh'])
        self.assertIsNone(events[1]['devices']['mini_fan']['status'])

    def test_status_expires_while_waiting_for_model_reply(self):
        m = fixture()
        responses = [tool_call('get_status', {}), text_reply('Nhiệt độ hiện tại39 độ.')]
        async def slow_reply(body):
            if len(responses) == 1:
                m.latest_sensor_data['last_seen_at'] = (datetime.now(UTC)-timedelta(minutes=2)).isoformat()
            return responses.pop(0)
        result = asyncio.run(Assistant(m, DeviceExecutor(m), http_post=slow_reply).handle('nhiệt độ'))
        self.assertNotIn('39', result['text'])
        self.assertIn('Chưa có dữ liệu mới', result['text'])

    def test_reconnected_broker_requires_new_telemetry(self):
        m = fixture()
        m.on_disconnect(m.client, None, 1)
        self.assertFalse(m.get_sensor_snapshot()['freshness']['data_fresh'])
        message = SimpleNamespace(topic='v1/devices/me/telemetry', payload=b'{"temperature":29,"humidity":60,"light":50}')
        m.on_message(m.client, None, message)
        self.assertTrue(m.get_sensor_snapshot()['freshness']['data_fresh'])

    def test_AI_heartbeat_does_not_republish_stale_analysis(self):
        m = fixture(300)
        published = []
        m.publish_json = lambda *args, **kwargs: published.append(args)
        detector = SimpleNamespace(latest=lambda: {'event':'high_temperature', 'status':'critical', 'score':.9})
        publisher = AiResultPublisher(m, detector=detector)
        publisher.publish()
        self.assertFalse(published)
        m.latest_sensor_data['last_seen_at'] = datetime.now(UTC).isoformat()
        publisher.publish()
        self.assertEqual(len(published), 1)

    def test_broker_connection_is_not_device_freshness(self):
        m = fixture(300)
        snapshot = m.get_sensor_snapshot()
        self.assertTrue(snapshot['freshness']['broker_connected'])
        self.assertFalse(snapshot['freshness']['data_fresh'])
        self.assertIsNone(snapshot['sensors']['dht20']['temperature'])
        self.assertIsNone(m.get_device_snapshot()['mini_fan']['status'])
        self.assertEqual(snapshot['historical']['sensors']['dht20']['temperature'], 39)

    def test_fresh_values_are_preserved_without_mutating_history_cache(self):
        m = fixture()
        self.assertTrue(m.get_sensor_snapshot()['freshness']['data_fresh'])
        self.assertEqual(m.get_sensor_readings_snapshot()['dht20']['temperature'], 39)
        m.latest_sensor_data['last_seen_at'] = (datetime.now(UTC)-timedelta(seconds=60)).isoformat()
        self.assertIsNone(m.get_sensor_readings_snapshot()['dht20']['temperature'])
        self.assertEqual(m.latest_sensor_data['sensors']['dht20']['temperature'], 39)

    def test_disconnected_broker_invalidates_even_recent_data(self):
        m = fixture(0, False)
        self.assertFalse(m.get_sensor_snapshot()['freshness']['data_fresh'])

    def test_missing_invalid_or_future_timestamp_is_unknown(self):
        for timestamp in [None, 'broken', datetime.now().isoformat(), (datetime.now(UTC)+timedelta(seconds=10)).isoformat()]:
            self.assertFalse(assess(timestamp, True, 15)['data_fresh'])

    def test_expired_attributes_not_refreshed_by_sensor_telemetry(self):
        m = fixture()
        m.attribute_device_states['mini_fan'] = True
        m._attribute_seen['mini_fan'] = (datetime.now(UTC)-timedelta(minutes=5)).isoformat()
        m._device_seen['mini_fan'] = m._attribute_seen['mini_fan']
        self.assertIsNone(m.get_device_snapshot()['mini_fan']['status'])

    def test_assistant_tool_null_current_explicit_history(self):
        m = fixture(300)
        result = Assistant(m, DeviceExecutor(m)).run_tool('get_status', {})
        self.assertFalse(result['data_fresh'])
        self.assertIsNone(result['temperature_c'])
        self.assertIsNone(result['devices']['fan'])
        self.assertEqual(result['ai']['status'], 'unknown')

    def test_model_cannot_restate_stale_readings_as_current(self):
        m = fixture(300)
        llm = ScriptedLLM(tool_call('get_status', {}), text_reply('Nhiệt độ hiện tại 39 độ, quạt đang bật.'))
        result = asyncio.run(Assistant(m, DeviceExecutor(m), http_post=llm).handle('nhiệt độ hiện tại'))
        self.assertNotIn('39', result['text'])
        self.assertIn('Chưa có dữ liệu mới', result['text'])

    def test_runtime_API_masks_AI_and_readings(self):
        m = fixture(300)
        detector = SimpleNamespace(latest=lambda: {'status':'critical', 'score':.9})
        app = {'mqtt':m, 'devices':DeviceExecutor(m), 'ai_publisher':SimpleNamespace(detector=detector)}
        state = runtime_state(app)
        self.assertFalse(state['freshness']['data_fresh'])
        self.assertIsNone(state['sensors']['dht20']['temperature'])
        self.assertEqual(state['ai']['status'], 'unknown')

    def test_current_dashboard_payload_expires_while_history_preserved(self):
        m = fixture(300)
        m.history.append(m.latest_sensor_data)
        point = m.history.latest()
        payload = current_point_payload(m, point)
        self.assertFalse(payload['freshness']['data_fresh'])
        self.assertIsNone(payload['sensors']['dht20']['temperature'])
        self.assertEqual(payload['historical']['sensors']['dht20']['temperature'], 39)
        self.assertEqual(m.history.latest()['sensors']['dht20']['temperature'], 39)


if __name__ == '__main__':
    unittest.main(verbosity=2)
