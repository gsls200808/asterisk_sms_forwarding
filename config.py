# config.py
import os

class Config:
    # 从环境变量或默认值获取认证信息
    USER_DATA = {
        os.getenv('SMS_ADMIN_USER', 'admin'): os.getenv('SMS_ADMIN_PASSWORD', 'admin123')
    }

    # 企业微信机器人 WebHook 地址
    WECOM_WEBHOOK = os.getenv('WECOM_WEBHOOK_URL', 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=你的机器人key')

    # 日志文件路径
    LOG_FILE_PATH = os.getenv('LOG_FILE_PATH', '/var/log/asterisk/sms_wecom_error.log')

    # Flask 配置
    SECRET_KEY = os.getenv('SECRET_KEY', 'your-secret-key-here')

    # MQTT 配置
    MQTT_BROKER = os.getenv('MQTT_BROKER', 'broker.emqx.io')
    MQTT_PORT = int(os.getenv('MQTT_PORT', 1883))
    MQTT_TOPIC = os.getenv('MQTT_TOPIC', 'sms/A1:B2:C3:D4:E5:F4/down')
    # 设备名映射
    DEVICE_MAP = {
        "设备1": "quectel0",
        # 可以继续添加其他映射
    }