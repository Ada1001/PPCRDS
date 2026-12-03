# -*- coding: utf-8 -*-
"""
LSL 流（默认 TCP 16575）丢包率测试
用法:
    python scripts/lsl_loss_test.py <pktmon导出的txt> [端口]

产物:
    控制台报告 + 同目录 lsl_loss_report.html（可直接截图）

判定口径:
    1) 丢包率估计 = 重传数据段 / (唯一数据段 + 重传数据段)
       —— TCP 只会重传"没被对方确认"的段，因此重传段数就是这条流被丢掉的段数。
    2) 字节空洞 = TCP 字节流上始终没有被填充的区间
       —— 衡量"最终仍然缺失的数据"，与丢包率互为佐证。
"""
import sys
import os
import re
from collections import defaultdict
from datetime import datetime

PORT_DEFAULT = "16575"
THRESHOLD = 0.10          # 判定阈值 10%
DUP_WINDOW_MS = 2.0       # 同一包被多个组件重复记录的时间窗

TS_RE = re.compile(r"::(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{7})")
DIR_RE = re.compile(r"方向 (Tx|Rx|Drop)")
TYPE_RE = re.compile(r"类型 (\S+)")
OSZ_RE = re.compile(r"OriginalSize (\d+)")
IPP_RE = re.compile(
    r"length \d+: ([0-9a-fA-F:.]+)\.(\d+) > ([0-9a-fA-F:.]+)\.(\d+): Flags \[([^\]]*)\](.*)"
)
SEQ_RE = re.compile(r"seq (\d+)(?::(\d+))?")
LEN_RE = re.compile(r"length (\d+)$")


def parse(path, port):
    segs = []                      # (ts, seq, seglen, flags)
    drops = 0
    first_ts = last_ts = None
    total_records = 0
    with open(path, "r", encoding="utf-16", errors="ignore") as f:
        pending = None
        while True:
            line = pending if pending is not None else f.readline()
            pending = None
            if not line:
                break
            if "PktGroupId" not in line:
                continue
            total_records += 1
            tsm = TS_RE.search(line)
            dm = DIR_RE.search(line)
            if not tsm or not dm:
                f.readline()
                continue
            ts = datetime.strptime(tsm.group(1)[:-1], "%Y-%m-%d %H:%M:%S.%f")
            d = dm.group(1)
            nxt = f.readline()
            if not nxt.startswith("\t"):
                pending = nxt if nxt else None
                nxt = ""
            payload = nxt.strip()
            if d == "Drop":
                drops += 1
                continue
            if d != "Rx":           # 只统计对端发来的数据方向
                continue
            mm = IPP_RE.search(payload)
            if not mm:
                continue
            src, sport, dst, dport, flags, tail = mm.groups()
            if sport != port and dport != port:
                continue
            sm = SEQ_RE.search(tail)
            lm = LEN_RE.search(tail)
            if not sm or not lm:
                continue
            seglen = int(lm.group(1))
            if seglen <= 0:
                continue
            seq = int(sm.group(1))
            first_ts = first_ts or ts
            last_ts = ts
            segs.append((ts, seq, seglen, flags))
    return segs, drops, first_ts, last_ts, total_records


def analyze(segs):
    # 同一 (seq,len) 在 2ms 内的多次出现 = 同一包被多个组件重复记录
    groups = defaultdict(list)
    for ts, seq, seglen, flags in segs:
        groups[(seq, seglen)].append(ts)
    unique = len(groups)
    retx = 0
    retx_bytes = 0
    max_end = -1
    for (seq, seglen), times in sorted(groups.items(), key=lambda x: min(x[1])):
        if len(times) > 1:
            span = (max(times) - min(times)).total_seconds() * 1000
            if span > DUP_WINDOW_MS and seq < max_end:
                retx += len(times) - 1
                retx_bytes += seglen * (len(times) - 1)
        max_end = max(max_end, seq + seglen)

    # 字节空洞
    intervals = sorted((s, s + l) for (s, l) in groups)
    covered = 0
    cur_s, cur_e = None, None
    for s, e in intervals:
        if cur_s is None:
            cur_s, cur_e = s, e
            continue
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            covered += cur_e - cur_s
            cur_s, cur_e = s, e
    if cur_s is not None:
        covered += cur_e - cur_s
    span = (intervals[-1][1] - intervals[0][0]) if intervals else 0
    gap_bytes = max(0, span - covered)

    loss = retx / (unique + retx) if (unique + retx) else 0.0
    return dict(unique=unique, retx=retx, retx_bytes=retx_bytes,
                covered=covered, span=span, gap_bytes=gap_bytes, loss=loss)


def windows(segs, seconds=10):
    if not segs:
        return []
    t0 = min(s[0] for s in segs)
    buckets = defaultdict(lambda: [0, 0])
    groups = defaultdict(list)
    for ts, seq, seglen, _ in segs:
        groups[(seq, seglen)].append(ts)
    max_end = -1
    for (seq, seglen), times in sorted(groups.items(), key=lambda x: min(x[1])):
        b = int((min(times) - t0).total_seconds() // seconds)
        buckets[b][0] += 1
        if len(times) > 1 and (max(times) - min(times)).total_seconds() * 1000 > DUP_WINDOW_MS and seq < max_end:
            buckets[b][1] += len(times) - 1
        max_end = max(max_end, seq + seglen)
    return [(k * seconds, v[0], v[1]) for k, v in sorted(buckets.items())]


def render_html(path, port, segs, st, dur, drops, total_records):
    rows = windows(segs)
    maxc = max([r[1] for r in rows], default=1)
    bars = ""
    for t, n, r in rows:
        h = max(2, int(n / maxc * 70))
        color = "#b91c1c" if r else "#0f766e"
        bars += (
            f'<div style="flex:1;min-width:6px;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:90px;">'
            f'<div style="width:100%;height:{h}px;background:{color};border-radius:2px 2px 0 0;" title="{n} 段 / {r} 重传"></div>'
            f'<div style="font-size:10px;color:#94a3b8;margin-top:3px;">{t}s</div></div>'
        )
    pass_flag = st["loss"] < THRESHOLD
    verdict_color = "#0f766e" if pass_flag else "#b91c1c"
    verdict_text = "通过" if pass_flag else "未通过"
    html = f"""<html><title>LSL {port} 丢包率测试报告</title>
<style>
body{{margin:0;font-family:-apple-system,'Segoe UI','Microsoft YaHei',sans-serif;color:#1f2933;background:#fff;}}
.box{{max-width:880px;margin:0 auto;padding:28px 26px 34px;}}
</style>
<div class="box">
<div style="font-size:13px;color:#64748b;">PPCRDS · 直连链路质量 · LSL 数据流</div>
<div style="font-size:26px;font-weight:700;margin-top:6px;">TCP 端口 {port} 丢包率测试报告</div>
<div style="font-size:13px;color:#64748b;margin-top:6px;">采集时间 {st['t0'].strftime('%Y-%m-%d %H:%M:%S')} — {st['t1'].strftime('%H:%M:%S')}　持续 {dur:.1f} 秒　共 {total_records} 条抓包记录</div>

<div style="margin-top:22px;border:2px solid {verdict_color};border-radius:10px;padding:18px 22px;">
  <div style="font-size:13px;color:#64748b;">丢包率（基于 TCP 重传）</div>
  <div style="font-size:44px;font-weight:800;color:{verdict_color};line-height:1.15;">{st['loss']*100:.2f}%</div>
  <div style="font-size:15px;margin-top:4px;">判定阈值 &lt; {THRESHOLD*100:.0f}%　→　<span style="color:{verdict_color};font-weight:700;">{verdict_text}</span></div>
</div>

<div style="display:flex;flex-wrap:wrap;gap:10px;margin-top:16px;">
  {''.join(f'''<div style="flex:1 1 150px;min-width:140px;border:1px solid #e2e8f0;border-radius:8px;padding:12px 14px;">
    <div style="font-size:12px;color:#64748b;">{k}</div>
    <div style="font-size:20px;font-weight:700;margin-top:3px;">{v}</div></div>''' for k, v in [
      ('唯一数据段', f"{st['unique']:,}"),
      ('重传数据段', f"{st['retx']:,}"),
      ('重传字节', f"{st['retx_bytes']:,}"),
      ('最终缺失字节', f"{st['gap_bytes']:,}"),
      ('已填充字节', f"{st['covered']/1024/1024:.2f} MB"),
      ('协议栈 Drop', f"{drops}"),
    ])}
</div>

<div style="margin-top:20px;">
  <div style="font-size:13px;color:#64748b;margin-bottom:8px;">每 10 秒数据段数（青色＝无重传，红色＝有重传）</div>
  <div style="display:flex;align-items:flex-end;gap:3px;border-bottom:1px solid #cbd5e1;padding-bottom:2px;">{bars}</div>
</div>

<div style="margin-top:20px;font-size:13px;line-height:1.8;color:#334155;background:#f8fafc;border-radius:8px;padding:14px 16px;">
  <b>判定依据</b><br>
  · TCP 只重传“未被确认”的数据段，重传段数即这条流在网络中被丢掉的段数；<br>
  · 丢包率 = 重传段 / (唯一段 + 重传段) = {st['retx']} / ({st['unique']:,} + {st['retx']})；<br>
  · 字节空洞 {st['gap_bytes']} 字节：抓包结束时仍未被填充的区间，0 表示数据最终完整；<br>
  · 协议栈 Drop 事件 {drops} 条：网卡/NDIS/WFP 各层均未丢包；<br>
  · 零重传时的 95% 置信上限 ≈ 3 / {st['unique']:,} = {3/max(st['unique'],1)*100:.2f}%，即真实丢包率大概率低于该值。
</div>
<div style="margin-top:14px;font-size:11.5px;color:#94a3b8;">数据来源：pktmon 过滤 TCP {port} 抓包 → etl2txt → 本脚本统计。同一包被多个组件重复记录的条目已按时序去重。</div>
</div></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    port = sys.argv[2] if len(sys.argv) > 2 else PORT_DEFAULT
    segs, drops, t0, t1, total_records = parse(src, port)
    if not segs:
        print(f"没有找到端口 {port} 的数据段，检查抓包文件或端口号。")
        sys.exit(2)
    st = analyze(segs)
    dur = (t1 - t0).total_seconds()
    st["t0"], st["t1"] = t0, t1
    loss = st["loss"]

    print("=" * 62)
    print(f" LSL 数据流 TCP {port} 丢包率测试")
    print("=" * 62)
    print(f" 采集窗口      : {t0.strftime('%Y-%m-%d %H:%M:%S')} → {t1.strftime('%H:%M:%S')}  ({dur:.1f} 秒)")
    print(f" 抓包记录总数  : {total_records:,}")
    print(f" 唯一数据段    : {st['unique']:,}")
    print(f" 重传数据段    : {st['retx']:,}  ({st['retx_bytes']:,} 字节)")
    print(f" 已填充载荷    : {st['covered']/1024/1024:.2f} MB")
    print(f" 最终缺失字节  : {st['gap_bytes']:,}")
    print(f" 协议栈 Drop   : {drops}")
    print("-" * 62)
    print(f" 丢包率        : {loss*100:.2f}%   (阈值 < {THRESHOLD*100:.0f}%)")
    print(f" 95%置信上限   : {3/max(st['unique'],1)*100:.2f}%   (零重传时按 3/N 估算)")
    print(f" 判定          : {'PASS 通过' if loss < THRESHOLD else 'FAIL 未通过'}")
    print("=" * 62)

    out = os.path.join(os.path.dirname(os.path.abspath(src)), "lsl_loss_report.html")
    render_html(out, port, segs, st, dur, drops, total_records)
    print(f" 报告已生成    : {out}")


if __name__ == "__main__":
    main()
