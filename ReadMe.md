安装依赖

```
/opt/rh/rh-python38/root/usr/bin/pip3.8 install flask flask-httpauth requests
/opt/rh/rh-python38/root/usr/bin/pip3.8 uninstall -y urllib3
/opt/rh/rh-python38/root/usr/bin/pip3.8 install urllib3==1.26.18
/opt/rh/rh-python38/root/usr/bin/pip3.8 install python-dotenv
/opt/rh/rh-python38/root/usr/bin/pip3.8 install paho-mqtt
```



克隆本项目

```
git clone
```

修改以下配置，改成你自己的，mqtt配置务必修改或留空，否则可能存在意外的发信操作。

```
WECOM_WEBHOOK_URL=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=你的机器人key

MQTT_BROKER=broker.emqx.io
MQTT_PORT=1883
MQTT_TOPIC=sms/A1:B2:C3:D4:E5:F4/down
```


添加开机自启

```
vi /etc/systemd/system/sms-sender.service
```

内容如下

```
[Unit]
Description=Asterisk SMS Sender Service
After=network.target
Wants=network.target

[Service]
Type=simple
User=root
Group=root
# 替换为你的app.py所在目录（比如/root/asterisk_sms）
WorkingDirectory=/root/asterisk_sms_forwarding
# 完整的启动命令（确保app.py路径正确）
ExecStart=/opt/rh/rh-python38/root/usr/bin/python3.8 /root/asterisk_sms_forwarding/app.py
Restart=always
RestartSec=5
StandardOutput=journal+console
StandardError=journal+console
TimeoutStartSec=30

[Install]
WantedBy=multi-user.target

```

启动和开机自启

 

```
sudo systemctl daemon-reload
sudo systemctl start sms-sender.service
sudo systemctl enable sms-sender.service
```

如果启动报错，排查错误后重启即可

```
sudo systemctl restart sms-sender.service
```

查看日志

```
tail -f /var/log/asterisk/sms_wecom_error.log
```

callback调用示例 内容为base64文本

```
curl --location 'http://127.0.0.1:5001/asterisk/forwardsms/callbackbase64' \
--header 'Content-Type: application/x-www-form-urlencoded' \
  -u admin:admin123 \
--data-urlencode 'sender=13800138000' \
--data-urlencode 'content_base64=5rWL6K+V55+t5L+h' \
--data-urlencode 'device=quectel0' \
--data-urlencode 'send_time=2024-01-01 12:00:00'

```

纯文本调用示例

```
curl --location 'http://127.0.0.1:5001/asterisk/forwardsms/callback' \
--header 'Content-Type: application/x-www-form-urlencoded' \
  -u admin:admin123 \
--data-urlencode 'sender=13800138000' \
--data-urlencode 'content=测试短信' \
--data-urlencode 'device=quectel0' \
--data-urlencode 'send_time=2024-01-01 12:00:00'
  
```

拨号计划调用

vi /etc/asterisk/extensions_custom.conf

sms日志部分添加

```
; 新增：调用Python脚本处理来电（参数可根据脚本需求调整）
exten => _.,n,ExecIf($["${EXTEN}" != "h"]?System(curl --location --silent --show-error 'http://127.0.0.1:5001/asterisk/forwardsms/callback' --header 'Content-Type: application/x-www-form-urlencoded' -u admin:admin123 --data-urlencode 'sender=${CALLERID(num)}' --data-urlencode 'content=INCOMING_CALL' --data-urlencode 'device=${QUECTELNAME}' --data-urlencode 'send_time=${STRFTIME(${EPOCH},,%Y-%m-%d %H:%M:%S)}'))
```

拨号到from-trunk上下文前添加

```
; 新增：调用Python脚本处理来电（参数可根据脚本需求调整）
exten => _.,n,ExecIf($["${EXTEN}" != "h"]?System(curl --location --silent --show-error 'http://127.0.0.1:5001/asterisk/forwardsms/callback' --header 'Content-Type: application/x-www-form-urlencoded' -u admin:admin123 --data-urlencode 'sender=${CALLERID(num)}' --data-urlencode 'content=INCOMING_CALL' --data-urlencode 'device=${QUECTELNAME}' --data-urlencode 'send_time=${STRFTIME(${EPOCH},,%Y-%m-%d %H:%M:%S)}'))

```



重载拨号计划

```
asterisk -rx "dialplan reload"
```

