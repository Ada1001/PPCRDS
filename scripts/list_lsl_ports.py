# -*- coding: utf-8 -*-
"""列出当前局域网上所有 LSL 流及其运行时端口（端口由 liblsl 自动分配并写进 StreamInfo）。"""
import re
import sys
from pylsl import resolve_streams

streams = resolve_streams(wait_time=3.0)
if not streams:
    print("没有发现 LSL 流，请确认发送端程序已启动。")
    sys.exit(1)


def pick(xml, tag):
    m = re.search(rf"<{tag}>(.*?)</{tag}>", xml)
    return m.group(1) if m and m.group(1).strip() else "-"


rows = []
for s in streams:
    xml = s.as_xml()
    rows.append((
        s.name(),
        s.type(),
        s.channel_count(),
        pick(xml, "v4data_port"),
        pick(xml, "v4service_port"),
        pick(xml, "v6data_port"),
        pick(xml, "hostname"),
        s.source_id(),
    ))

w = [max(len(str(r[i])) for r in rows + [("流名称", "类型", "通道数", "IPv4数据端口", "IPv4服务端口", "IPv6数据端口", "主机", "source_id")])
     for i in range(8)]
header = ("流名称", "类型", "通道数", "IPv4数据端口", "IPv4服务端口", "IPv6数据端口", "主机", "source_id")

line = "+" + "+".join("-" * (w[i] + 2) for i in range(8)) + "+"
print(line)
print("| " + " | ".join(str(h).ljust(w[i]) for i, h in enumerate(header)) + " |")
print(line)
for r in rows:
    print("| " + " | ".join(str(v).ljust(w[i]) for i, v in enumerate(r)) + " |")
print(line)
print(f"共 {len(rows)} 路流。端口由 liblsl 从 16572 起按流的创建顺序自动分配；")
print("发现阶段走 UDP 16571 多播，数据阶段走上面列出的 TCP 端口。")
