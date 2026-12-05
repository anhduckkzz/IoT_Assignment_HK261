"""Deterministic transport boundary regression tests; no broker/network/key."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.mqtt_manager import MQTTManager
from domain.devices.device_executor import DeviceExecutor
from assistant import Assistant
from test_hear import ScriptedLLM, tool_call, text_reply


class Client:
    def __init__(self, manager, mode='ack'):
        self.manager, self.mode = manager, mode
        self.calls = []
    def is_connected(self):
        return self.mode != 'offline'
    def publish(self, topic, payload):
        self.calls.append((topic, payload))
        body = json.loads(payload)
        rid = topic.rsplit('/', 1)[-1]
        if self.mode == 'disconnect':
            self.manager.on_disconnect(self, None, 1)
        if self.mode in ['ack', 'wrong-id', 'wrong-value', 'string']:
            value = body['params']
            if self.mode == 'wrong-value': value = not value
            if self.mode == 'string': value = str(value)
            if self.mode == 'wrong-id': rid += '-wrong'
            self.manager.on_message(self, None, SimpleNamespace(
                topic='v1/devices/me/rpc/response/' + rid, payload=json.dumps(value).encode()))
        return SimpleNamespace(rc=1 if self.mode == 'publish-error' else 0)


def manager(mode='ack'):
    m = MQTTManager()
    m.rpc_timeout = .03
    m.client = Client(m, mode)
    return m


class ConfirmationTests(unittest.TestCase):
    def test_malformed_utf8_does_not_kill_callback(self):
        m = manager()
        m.on_message(m.client, None, SimpleNamespace(topic='v1/devices/me/rpc/response/bad', payload=b'\xff'))
        self.assertTrue(m.publish_rpc('setStateFAN', True)['ok'])

    def test_malformed_tool_args_never_publish(self):
        for args in [[], None, 'fan', {'devices':['fan'], 'on':'false'},
                     {'devices':'fan', 'on':False}, {'devices':[{}], 'on':True},
                     {'devices':[], 'on':True}]:
            with self.subTest(args=args):
                m = manager()
                result = Assistant(m, DeviceExecutor(m)).run_tool('set_device', args)
                self.assertIn('error', result)
                self.assertFalse(m.client.calls)

    def test_non_object_JSON_tool_args_return_safe_failure(self):
        m = manager()
        llm = ScriptedLLM(tool_call('set_device', ['fan']), text_reply('Đã bật quạt.'))
        result = asyncio.run(Assistant(m, DeviceExecutor(m), http_post=llm).handle('bật quạt'))
        self.assertFalse(m.client.calls)
        self.assertNotIn('Đã bật', result['text'])
        self.assertIn('không hợp lệ', result['text'])

    def test_numeric_sensor_and_device_value_paths_never_trust_cache(self):
        m = manager('drop')
        m.latest_sensor_data = {'sensors': {'dht20': {'temperature': 29}},
                               'devices': {'mini_fan': {'status': True, 'speed': 100}}}
        executor = DeviceExecutor(m)
        sensor = executor.set_sensor_value('temperature', 29)
        # Current catalog intentionally rejects adjustable values. Exercise the
        # legacy helper directly so future callers cannot restore false success.
        device = executor._control_normalized_value({'target':'mini_fan', 'property':'speed',
            'value':100, 'device_key':'mini_fan', 'field':'speed', 'method':'setFanSpeed', 'label':'fan'})
        self.assertFalse(sensor['ok'])
        self.assertFalse(device['ok'])
        self.assertEqual(sensor['reason'], 'timeout')
        self.assertEqual(device['reason'], 'timeout')
        self.assertEqual(len(m.client.calls), 2)
        self.assertFalse(sensor['changed'])
        self.assertFalse(device['changed'])

    def test_sensor_HTTP_waits_and_reports_unconfirmed(self):
        from api_server import handle_sensor_write
        m = manager('drop')
        async def body(): return {'value': 29}
        request = SimpleNamespace(app={'mqtt': m}, match_info={'sensor':'temperature'}, json=body)
        response = asyncio.run(handle_sensor_write(request))
        self.assertEqual(response.status, 409)
        self.assertFalse(json.loads(response.text)['ok'])

    def test_invalid_rpc_boolean_is_not_published(self):
        m = manager()
        self.assertFalse(m.publish_rpc('setStateFAN', 'false')['ok'])
        self.assertFalse(m.client.calls)

    def test_HTTP_failure_status_and_responsive_event_loop(self):
        from api_server import handle_set_device_state
        m = manager('drop')
        async def body(): return {'state': True}
        request = SimpleNamespace(app={'devices': DeviceExecutor(m)}, match_info={'target':'mini_fan'}, json=body)
        response = asyncio.run(handle_set_device_state(request))
        self.assertEqual(response.status, 409)
        self.assertFalse(json.loads(response.text)['ok'])

    def test_voice_rejects_legacy_publish_only_success(self):
        import importlib.util
        voice_path = Path(__file__).resolve().parents[3] / 'voice' / 'voice_control.py'
        spec = importlib.util.spec_from_file_location('voice_cp10', voice_path)
        voice = importlib.util.module_from_spec(spec); spec.loader.exec_module(voice)
        response = SimpleNamespace(ok=True, status_code=200, headers={'content-type':'application/json'}, json=lambda:{'ok':True})
        with patch.object(voice.requests, 'post', return_value=response):
            text = voice.set_state('mini_fan', True)
        self.assertNotIn('Đã bật', text)
        self.assertNotIn('đã phản hồi', text)

    def test_correct_ack_false_and_true(self):
        for state in [False, True]:
            m = manager()
            result = m.publish_rpc('setStateRGB', state)
            self.assertTrue(result['ok'])
            self.assertEqual(result['confirmation'], 'firmware_ack')
            self.assertFalse(result['physical_confirmed'])
            self.assertFalse(m._pending)

    def test_failures_never_success(self):
        for mode, reason in [('drop','timeout'),('wrong-id','timeout'),('wrong-value','ack_mismatch'),
                             ('string','ack_mismatch'),('offline','mqtt_disconnected'),
                             ('disconnect','mqtt_disconnected'),('publish-error','publish_failed')]:
            with self.subTest(mode=mode):
                m = manager(mode)
                result = m.publish_rpc('setStateFAN', True)
                self.assertFalse(result['ok'])
                self.assertEqual(result['reason'], reason)
                self.assertFalse(m._pending)

    def test_stale_true_cache_still_publishes_and_fails_without_ack(self):
        m = manager('drop')
        m.latest_sensor_data = {'devices': {'mini_fan': {'status': True}}}
        result = DeviceExecutor(m).control_device_state('mini_fan', True)
        self.assertFalse(result['ok'])
        self.assertEqual(len(m.client.calls), 1)

    def test_concurrent_request_ids_and_cleanup(self):
        m = manager()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda i: m.publish_rpc('setStateRGB', bool(i % 2)), range(40)))
        self.assertEqual(len({r['request_id'] for r in results}), 40)
        self.assertTrue(all(r['ok'] for r in results))
        self.assertFalse(m._pending)

    def test_reconnect_after_disconnect_failure(self):
        m = manager('offline')
        self.assertFalse(m.publish_rpc('setStateFAN', True)['ok'])
        m.client = Client(m)
        self.assertTrue(m.publish_rpc('setStateFAN', True)['ok'])

    def test_assistant_overrides_false_model_success_on_tool_failure(self):
        m = manager('drop')
        llm = ScriptedLLM(tool_call('set_device', {'devices':['fan'], 'on':True}), text_reply('Đã bật quạt.'))
        result = asyncio.run(Assistant(m, DeviceExecutor(m), http_post=llm).handle('bật quạt'))
        self.assertFalse(result['tool_results'][0]['result']['devices'][0]['ok'])
        self.assertNotIn('Đã bật', result['text'])
        self.assertIn('Chưa xác nhận', result['text'])

    def test_tool_execution_does_not_block_event_loop(self):
        m = manager('drop'); m.rpc_timeout = .15
        llm = ScriptedLLM(tool_call('set_device', {'devices':['fan'], 'on':True}), text_reply('done'))
        async def run():
            task = asyncio.create_task(Assistant(m, DeviceExecutor(m), http_post=llm).handle('bật quạt'))
            await asyncio.sleep(.01)
            self.assertFalse(task.done())
            return await task
        asyncio.run(run())


if __name__ == '__main__':
    unittest.main(verbosity=2)
