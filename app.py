#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import base64
import json
import logging
import subprocess
import re
import paho.mqtt.client as mqtt
import json


# 添加这一行来加载 .env 文件
from dotenv import load_dotenv
load_dotenv()  # 这会自动加载当前目录下的 .env 文件

from flask import Flask, request, jsonify, render_template
from flask_httpauth import HTTPBasicAuth
from config import Config
# 初始化 Flask 应用
app = Flask(__name__)
app.config.from_object(Config)

# 初始化 HTTP 基本认证
auth = HTTPBasicAuth()

# 使用配置中的认证账号密码
USER_DATA = Config.USER_DATA

# 企业微信机器人 WebHook 地址
WECOM_WEBHOOK = Config.WECOM_WEBHOOK

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(Config.LOG_FILE_PATH, encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# 初始化 MQTT 客户端
mqtt_client = mqtt.Client()

def on_connect(client, userdata, flags, rc):
    """MQTT 连接回调"""
    if rc == 0:
        logger.info("MQTT 连接成功")
        client.subscribe(Config.MQTT_TOPIC)
    else:
        logger.error(f"MQTT 连接失败，错误码: {rc}")

# app.py
def on_message(client, userdata, msg):
    """MQTT 消息接收回调"""
    try:
        payload = msg.payload.decode('utf-8')
        logger.info(f"收到 MQTT 消息: {payload}")

        # 解析 JSON 数据
        data = json.loads(payload)
        command = data.get("command")
        device = data.get("device")
        phone = data.get("phone")
        content = data.get("content")

        # 校验字段
        if command != "SEND_SMS":
            logger.warning("无效指令，忽略消息")
            return

        if not all([device, phone, content]):
            logger.warning("消息字段缺失，忽略消息")
            return

        # 使用设备名映射转换设备名
        mapped_device = Config.DEVICE_MAP.get(device, device)  # 如果未找到映射，则使用原始设备名
        logger.info(f"设备名映射：{device} -> {mapped_device}")

        # 调用短信发送逻辑
        success, result = execute_asterisk_sms_cmd(mapped_device, phone, content)
        if success:
            logger.info(f"短信发送成功: {result}")
        else:
            logger.error(f"短信发送失败: {result}")

    except Exception as e:
        logger.error(f"处理 MQTT 消息异常: {str(e)}")


# 设置回调函数
mqtt_client.on_connect = on_connect
mqtt_client.on_message = on_message

# 启动 MQTT 客户端（后台线程）
def start_mqtt_client():
    mqtt_client.connect(Config.MQTT_BROKER, Config.MQTT_PORT, 60)
    mqtt_client.loop_start()

def send_mqtt_uplink_message(topic_suffix, payload):
    """发送 MQTT 上行报文"""
    try:
        # 动态提取设备标识部分（假设 Config.MQTT_TOPIC 形如 "sms/device_id/down"）
        base_topic_parts = Config.MQTT_TOPIC.split("/")
        device_id = base_topic_parts[1]  # 提取设备 ID

        # 构造完整的 topic（结尾为 up）
        topic = f"sms/{device_id}/up"

        # 将 payload 转换为 JSON 字符串
        payload_str = json.dumps(payload, ensure_ascii=False)

        # 发送上行报文
        mqtt_client.publish(topic, payload_str)
        logger.info(f"MQTT 上行报文发送成功：topic={topic}, payload={payload_str}")
    except Exception as e:
        logger.error(f"MQTT 上行报文发送失败：{str(e)}")



# ========== 认证校验函数 ==========
@auth.verify_password
def verify_password(username, password):
    """校验账号密码"""
    if username in USER_DATA and USER_DATA[username] == password:
        return username
    return None

@auth.error_handler
def unauthorized():
    """认证失败返回的响应"""
    return jsonify({"code": 401, "msg": "请使用正确的账号密码登录"}), 401

def _process_sms_callback(sender, content, device, send_time):
    """处理短信回调的通用逻辑"""
    if not all([sender, content, device, send_time]):
        logger.warning("参数不完整，缺少必要字段")
        return jsonify({"code": 400, "msg": "参数不完整"}), 400

    # 根据不同需求选择不同的发送函数
    result = send_wecom_msg_no_decode(sender, content, device, send_time)
    if result:
        logger.info(f"短信通知发送成功，发件人：{sender}")

        # 反向查询设备映射，获取原始设备名
        original_device = device  # 默认使用传入的设备名
        for key, value in Config.DEVICE_MAP.items():
            if value == device:
                original_device = key
                break

        # 构造 MQTT 上行报文内容
        mqtt_payload = {
            "sender": sender,
            "content": content,
            "device": original_device,  # 使用反向查询得到的原始设备名
            "send_time": send_time
        }

        # 发送 MQTT 上行报文
        send_mqtt_uplink_message("sms", mqtt_payload)

        return jsonify({"code": 200, "msg": "发送成功", "data": result}), 200
    else:
        return jsonify({"code": 500, "msg": "发送失败"}), 500



def send_wecom_msg_no_decode(sender, content, device, send_time):
    """发送消息到企业微信机器人（不需要Base64解码）"""
    msg_content = (
        f"【Quectel EC20 短信通知】\n"
        f"时间：{send_time}\n"
        f"设备：{device}\n"
        f"发件人：{sender}\n"
        f"内容：{content}"
    )
    msg_data = {
        "msgtype": "text",
        "text": {
            "content": msg_content
        }
    }

    try:
        import requests
        import urllib3
        # 禁用 SSL 警告（解决 OpenSSL 版本问题）
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        response = requests.post(
            WECOM_WEBHOOK,
            json=msg_data,
            timeout=10,
            verify=False  # 临时禁用 SSL 验证解决 urllib3 问题
        )
        response.raise_for_status()
        return response.text
    except Exception as e:
        logger.error(f"发送企业微信消息失败: {str(e)}")
        return None

def parse_pjsip_endpoints(output):
    """解析PJSIP分机列表输出"""
    lines = output.strip().split('\n')
    endpoints = []

    current_endpoint = {}
    for line in lines:
        line = line.strip()
        if line.startswith('Endpoint:'):
            # 提取分机号和状态
            match = re.match(r'Endpoint:\s+([^/]+)/(\S+)\s+(\w+)\s+', line)
            if match:
                exten = match.group(1)  # 分机号
                state = match.group(3)  # 状态

                # 确定是否在线
                is_online = "Not in use" in line or "Avail" in line or "Active" in line
                status = "在线" if is_online else "离线"

                current_endpoint = {
                    'exten': exten,
                    'description': f"PJSIP分机 {exten}",
                    'type': 'sip',
                    'status': status
                }

                # 如果找到Contact行，说明是在线的
                if "Contact:" in output and exten in output:
                    # 查找是否有Contact行表明在线
                    for check_line in lines:
                        if f"{exten}/sip:" in check_line and ("Avail" in check_line or "Unknown" not in check_line):
                            current_endpoint['status'] = "在线"
                            break

                endpoints.append(current_endpoint)

    return endpoints

def parse_iax2_peers(output):
    """解析IAX2分机列表输出"""
    lines = output.strip().split('\n')
    peers = []

    for line in lines:
        # 跳过标题行和统计行
        if 'Name/Username' in line or 'iax2 peers' in line or line.strip() == '':
            continue

        # 按空白字符分割行
        parts = line.split()
        if len(parts) < 4:
            continue

        name = parts[0]  # 分机名称
        host = parts[1]  # 主机地址

        # 根据实际输出格式重新定位各字段
        # 格式：Name Host Mask Port Status... (后面可能有多个字段组成状态)
        # 如：220 192.168.11.19 (D) (null) 51116 OK (107 ms)

        # 从后往前查找，找到包含数字的字段（端口号）
        port = None
        status_start_idx = -1

        # 从右往左寻找端口号（纯数字）
        for i in range(len(parts) - 1, 2, -1):  # 至少保留前3个字段
            if parts[i].isdigit():
                port = parts[i]
                status_start_idx = i + 1
                break

        # 如果没找到明显的端口号，假设格式是固定的
        if port is None:
            # 尝试从第4个位置开始寻找状态
            for i in range(3, len(parts)):
                if parts[i].isdigit():  # 找到数字即认为是端口
                    port = parts[i]
                    status_start_idx = i + 1
                    break
            else:
                # 如果仍然找不到端口，使用默认策略
                port = parts[3] if len(parts) > 3 else "unknown"
                status_start_idx = 4

        # 提取状态信息（从状态起始位置到行尾）
        status_parts = parts[status_start_idx:] if status_start_idx < len(parts) else []
        full_status = " ".join(status_parts)

        # 解析最终状态
        final_status = "离线"
        full_status_upper = full_status.upper()

        if any(keyword in full_status_upper for keyword in ["OK", "REACHABLE", "AVAIL"]):
            final_status = "在线"
        elif any(keyword in full_status_upper for keyword in ["UNREACHABLE", "UNKNOWN", "LAGGED"]):
            final_status = "离线"
        else:
            final_status = "未知"

        # 描述信息
        description = f"IAX2分机 {name}"

        peer = {
            'exten': name,
            'description': description,
            'type': 'iax',
            'status': final_status
        }
        peers.append(peer)

    return peers



def get_endpoints_list():
    """获取分机列表"""
    try:
        # 获取 PJSIP 分机列表
        pjsip_result = subprocess.run(
            ['asterisk', '-rx', 'pjsip show endpoints'],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding='utf-8',
            timeout=10
        )

        endpoints = []
        if pjsip_result.returncode == 0:
            endpoints.extend(parse_pjsip_endpoints(pjsip_result.stdout))
        else:
            logger.error(f"获取PJSIP分机列表失败: {pjsip_result.stderr}")

        # 获取 IAX2 分机列表
        iax2_result = subprocess.run(
            ['asterisk', '-rx', 'iax2 show peers'],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding='utf-8',
            timeout=10
        )

        if iax2_result.returncode == 0:
            endpoints.extend(parse_iax2_peers(iax2_result.stdout))
        else:
            logger.error(f"获取IAX2分机列表失败: {iax2_result.stderr}")

        return endpoints

    except subprocess.TimeoutExpired:
        logger.error("获取分机列表超时")
        return []
    except Exception as e:
        logger.error(f"获取分机列表异常: {str(e)}")
        return []

@app.route('/asterisk/forwardsms/callback', methods=['POST'])
@auth.login_required
def forwardsms_callback():
    """接收 Asterisk 短信回调的接口（不需要Base64解码）"""
    try:
        sender = request.form.get('sender', '').strip()
        content = request.form.get('content', '').strip()  # 直接获取原文，不进行Base64解码
        device = request.form.get('device', '').strip()
        send_time = request.form.get('send_time', '').strip()

        return _process_sms_callback(sender, content, device, send_time)
    except Exception as e:
        logger.error(f"接口处理异常: {str(e)}")
        return jsonify({"code": 500, "msg": f"服务器内部错误: {str(e)}"}), 500

@app.route('/asterisk/forwardsms/callbackbase64', methods=['POST'])
@auth.login_required
def forwardsms_callback_base64():
    """接收 Asterisk 短信回调的接口（需要Base64解码）"""
    try:
        sender = request.form.get('sender', '').strip()
        content_base64 = request.form.get('content_base64', '').strip()  # 获取Base64编码的内容
        device = request.form.get('device', '').strip()
        send_time = request.form.get('send_time', '').strip()

        if not all([sender, content_base64, device, send_time]):
            logger.warning("参数不完整，缺少必要字段")
            return jsonify({"code": 400, "msg": "参数不完整"}), 400

        # 对于需要解码的情况，先解码再调用通用处理函数
        try:
            # 修复 Base64 解码问题 - 处理 padding 问题
            content_bytes = content_base64.encode('utf-8')
            missing_padding = len(content_bytes) % 4
            if missing_padding:
                content_bytes += b'=' * (4 - missing_padding)
            decoded_content = base64.b64decode(content_bytes).decode('utf-8')
        except Exception as e:
            logger.error(f"Base64 解码失败: {str(e)}")
            decoded_content = f"Base64 解码失败: {str(e)}"

        return _process_sms_callback(sender, decoded_content, device, send_time)
    except Exception as e:
        logger.error(f"接口处理异常: {str(e)}")
        return jsonify({"code": 500, "msg": f"服务器内部错误: {str(e)}"}), 500

@app.route('/asterisk/forwardsms/callback', methods=['GET'])
@auth.login_required  # 添加认证装饰器
def test_callback():
    return jsonify({"code": 200, "msg": "接口正常运行"}), 200

def execute_asterisk_sms_cmd(device, phone, content):
    """执行 asterisk 发送短信命令"""
    try:
        # 构造命令：asterisk -rx 'quectel sms 设备名 手机号 "内容"'
        cmd = [
            'asterisk',
            '-rx',
            f'quectel sms {device} {phone} "{content}"'
        ]
        # 执行命令，捕获输出和错误
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding='utf-8',
            timeout=30  # 超时时间30秒
        )
        # 检查命令执行状态
        if result.returncode == 0:
            logger.info(f"短信发送成功：设备={device}, 手机号={phone}, 内容={content}, 输出={result.stdout}")
            return True, result.stdout
        else:
            logger.error(f"短信发送失败：设备={device}, 手机号={phone}, 错误={result.stderr}")
            return False, result.stderr
    except subprocess.TimeoutExpired:
        logger.error(f"短信发送超时：设备={device}, 手机号={phone}")
        return False, "命令执行超时（30秒）"
    except Exception as e:
        logger.error(f"执行发送短信命令异常：{str(e)}")
        return False, str(e)

# 新增：获取分机列表接口
@app.route('/get_endpoints', methods=['GET'])
@auth.login_required
def get_endpoints():
    """获取分机列表"""
    try:
        endpoints = get_endpoints_list()
        return jsonify({
            "code": 200,
            "msg": "获取分机列表成功",
            "data": endpoints
        }), 200
    except Exception as e:
        logger.error(f"获取分机列表异常：{str(e)}")
        return jsonify({"code": 500, "msg": f"服务器内部错误：{str(e)}"}), 500

# 核心优化：根路径 '/' 指向短信发送页面
@app.route('/')
@auth.login_required  # 添加认证装饰器
def index():
    """根路径 - 短信发送可视化页面"""
    return render_template('index.html')

# 保留原路径（兼容万一需要的场景）
@app.route('/send_sms_page')
@auth.login_required  # 添加认证装饰器
def forwardsms_page():
    return render_template('index.html')

@app.route('/send_sms', methods=['POST'])
@auth.login_required  # 添加认证装饰器
def send_sms():
    """处理短信发送请求的接口"""
    try:
        # 获取 JSON 格式的请求数据
        data = request.get_json()
        if not data:
            return jsonify({"code": 400, "msg": "请提交 JSON 格式数据"}), 400
        
        # 提取并校验参数
        device = data.get('device', '').strip()
        phone = data.get('phone', '').strip()
        content = data.get('content', '').strip()
        
        if not device:
            return jsonify({"code": 400, "msg": "设备名称不能为空"}), 400
        if not phone:
            return jsonify({"code": 400, "msg": "目标手机号不能为空"}), 400
        if not content:
            return jsonify({"code": 400, "msg": "短信内容不能为空"}), 400
        
        # 执行发送命令
        success, msg = execute_asterisk_sms_cmd(device, phone, content)
        if success:
            return jsonify({"code": 200, "msg": f"短信发送成功！{msg}"}), 200
        else:
            return jsonify({"code": 500, "msg": f"短信发送失败：{msg}"}), 500
    
    except Exception as e:
        logger.error(f"处理短信发送请求异常：{str(e)}")
        return jsonify({"code": 500, "msg": f"服务器内部错误：{str(e)}"}), 500

if __name__ == "__main__":
    # 安装依赖提示（首次运行需执行）
    print("提示：首次运行请先安装依赖：pip3 install flask flask-httpauth requests")

    # 启动 MQTT 客户端
    start_mqtt_client()
    # 启动 Flask 服务，端口为 5001
    app.run(
        host='0.0.0.0',
        port=5001,
        debug=False
    )
