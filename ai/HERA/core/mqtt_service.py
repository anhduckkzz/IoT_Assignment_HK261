"""
MQTT Service
=============
Re-export MQTTManager (core/mqtt_manager.py) as MQTTService for backward compatibility.
"""

from core.mqtt_manager import MQTTManager

# Alias for backward compatibility with existing code
MQTTService = MQTTManager
