"""Offline, interactive ISCB topology view. Only declared transitions become arrows."""
from __future__ import annotations

from collections import defaultdict, deque
from html import escape
from unicodedata import east_asian_width

WIDTH = 310
NAMES = {"script": "处理", "dataretriever": "取数", "dataloader": "写入"}


def wrap(text, columns):
    result, line, size = [], "", 0
    for char in text:
        width = 2 if east_asian_width(char) in "WFA" else 1.2
        if size + width > columns and line:
            result.append(line)
            line, size = "", 0
        line += char
        size += width
    return result + [line]


def ranks(nodes, edges):
    """Only use prerequisites to order the canvas. Keep feedback and parallel edges."""
    parents = defaultdict(list)
    children = defaultdict(list)
    for a, b in edges:
        parents[b].append(a)
        children[a].append(b)
    left = {n: len(parents[n]) for n in nodes}
    ready = [n for n in nodes if not left[n]]
    row, col = {}, {}
    level = -1
    while left:
        if not ready:  # A cycle has no free start. Draw its return edge in a side track.
            ready = [min(left, key=left.get)]
        occupied, upcoming = set(), []
        level += 1
        for n in ready:
            prev = max((p for p in parents[n] if p in row), key=row.get, default=None)
            x = col.get(prev, 0)
            if x in occupied:
                x = next(k for k in range(len(ready)) if k not in occupied)
            row[n], col[n] = level, x
            occupied.add(x)
            del left[n]
        for n in ready:
            for target in children[n]:
                if target in left:
                    left[target] -= 1
                    if not left[target]:
                        upcoming.append(target)
        ready = upcoming
    return row, col, children, parents


def layout(scope, clean):
    nodes = {x["id"]: x for x in scope["nodes"]}
    links = scope["links"]
    edges = [(e["source"], e["target"]) for e in links]
    row, col, children, parents = ranks(nodes, edges)
    # Keep a shared terminal near the lane supplying most incoming paths.
    for n in scope["end_node_ids"]:
        if parents[n] and not children[n] and sum(k == row[n] for k in row.values()) == 1:
            lanes = sorted(col[p] for p in parents[n])
            col[n] = lanes[(len(lanes)-1)//2]
    captions = [wrap(e.get("caption") or ("条件待核" if e["has_condition"] else ""), 28) for e in links]
    text = {n: wrap(clean(x["name"]) or "未命名节点", 31) for n, x in nodes.items()}
    # Each bypass owns a rail for its entire vertical span. Keep port captions out
    # of adjacent lanes and allocate a fresh port even for parallel transitions.
    rails, ports, direct, track = defaultdict(list), defaultdict(list), set(), {}
    spans = []
    for i, (a, b) in enumerate(edges):
        if col[a] == col[b] and row[b] == row[a] + 1 and (a, b) not in direct:
            direct.add((a, b))
            continue
        gap = (0 if col[a] == 0 else col[a] + 1) if col[a] == col[b] else col[a] + int(col[a] < col[b])
        spans.append((abs(row[b] - row[a]), i, gap))
    for _, i, gap in sorted(spans):
        a, b = edges[i]
        first, last = sorted((row[a], row[b]))
        slot = next((s for s, end in enumerate(rails[gap])
                     if all(last < lo or first > hi for lo, hi in end)), len(rails[gap]))
        if slot == len(rails[gap]):
            rails[gap].append([])
        rails[gap][slot].append((first, last))
        track[i] = gap, slot
        ports[a, gap].append((i, 0))
        if gap in (col[b], col[b] + 1):
            ports[b, gap].append((i, 1))

    ncols = max(col.values(), default=0) + 1
    def label_width(caption):
        return 20 + 7 * min(28, max(len(t) for t in caption)*2)

    pads = defaultdict(lambda: 32)
    for i, (gap, _) in track.items():
        key = (gap, col[edges[i][0]])
        if captions[i][0]:
            pads[key] = max(pads[key], label_width(captions[i]) + 28)
    for slots in ports.values():
        slots.sort(key=lambda it: (1-it[1], (1 if it[1] else -1) *
                                   abs(row[edges[it[0]][0]] - row[edges[it[0]][1]])))
    port_height = max((len(cap) for cap in captions), default=1) * 17 + 17
    lefts, rail_x, width = {}, {}, 22
    for gap in range(ncols + 1):
        if rails[gap]:
            if gap:
                width += pads[gap, gap-1]
            for slot in (reversed(range(len(rails[gap]))) if gap == 0 else range(len(rails[gap]))):
                rail_x[gap, slot] = width
                width += 19
            if gap < ncols:
                width += pads[gap, gap] - 19
        elif 0 < gap < ncols:
            width += 60
        if gap < ncols:
            lefts[gap] = width
            width += WIDTH
    width += 22
    row_height, row_gap = defaultdict(int), defaultdict(lambda: 34)
    cross = defaultdict(list)
    for n in nodes:
        count = max(len(ports[n, col[n]]), len(ports[n, col[n]+1]))
        row_height[row[n]] = max(row_height[row[n]], 56, 23 + len(text[n]) * 19, count * port_height + 10)
    for i, (a, b) in enumerate(edges):
        if i not in track and captions[i][0]:
            row_gap[row[a]] = max(row_gap[row[a]], len(captions[i]) * 17 + 43)
        if i in track and track[i][0] not in (col[b], col[b] + 1):
            cross[row[b]].append(i)
    tops, height = {}, 35
    for k in sorted(row_height):
        height += 16 * len(cross[k])
        tops[k] = height
        height += row_height[k] + row_gap[k]
    boxes = {n: (lefts[col[n]], tops[row[n]], WIDTH, row_height[row[n]]) for n in nodes}

    def port(n, gap, key):
        x, y, w, h = boxes[n]
        slots = ports[n, gap]
        return (x if gap == col[n] else x+w, y + h//2 + round((slots.index(key)-(len(slots)-1)/2)*port_height))

    paths = []
    for i, (a, b) in enumerate(edges):
        x, y, w, h = boxes[a]
        tx, ty, tw, _ = boxes[b]
        if i not in track:
            route = [(x+w//2, y+h), (tx+tw//2, ty)]
            center = (x+w//2, y+h+row_gap[row[a]]//2)
        else:
            gap, slot = track[i]
            rx = rail_x[gap, slot]
            sx, sy = port(a, gap, (i, 0))
            route = [(sx, sy), (rx, sy)]
            if gap in (col[b], col[b]+1):
                ex, ey = port(b, gap, (i, 1))
                route.extend([(rx, ey), (ex, ey)])
            else:
                # A transition crossing several columns must travel above the boxes.
                j = cross[row[b]].index(i)
                ey = ty - 16*(j+1)
                ex = tx + (tw//4 if rx < tx else tw*3//4)
                route.extend([(rx, ey), (ex, ey), (ex, ty)])
            center = (sx + (1 if rx > sx else -1)*(label_width(captions[i])//2+13), sy)
        paths.append((route, captions[i], center))
    return boxes, text, paths, width, height, children, parents


def text_lines(lines, x, y, size):
    start = y - (len(lines)-1)*(size+4)/2
    return "".join(f'<text x="{x}" y="{start+i*(size+4)}">{escape(t)}</text>' for i,t in enumerate(lines))


def draw(scope, prefix, clean):
    boxes, lines, paths, width, height, children, parents = layout(scope, clean)
    nodes = {n["id"]: n for n in scope["nodes"]}
    refs = {n: f"n{prefix}_{i}" for i, n in enumerate(nodes)}
    reached = set(scope["starter_node_ids"])
    queue = deque(reached)
    while queue:
        for v in children[queue.popleft()]:
            if v not in reached:
                queue.append(v)
                reached.add(v)
    ends = set(scope["end_node_ids"])
    queue = deque(ends)
    can_finish = set(ends)
    while queue:
        for v in parents[queue.popleft()]:
            if v not in can_finish:
                can_finish.add(v)
                queue.append(v)
    chart = [f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="group" aria-label="服务流程">']
    chart.append(f'<defs><marker id="arr{prefix}" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto" viewBox="0 0 10 10"><path fill="#567294" d="M0 0 10 5 0 10z"/></marker></defs>')
    labels, options, warnings = [], [], []
    if not nodes:
        warnings.append("没有可绘制的节点")
    for i, (link, (points, caption, (x, y))) in enumerate(zip(scope["links"], paths)):
        a, b = link["source"], link["target"]
        data = f'data-from="{refs[a]}" data-to="{refs[b]}"'
        line = " ".join(f"{u},{v}" for u,v in points)
        chart.append(f'<g class="wire" {data} data-label="{escape("".join(caption))}"><polyline class="halo" points="{line}"/><polyline points="{line}" marker-end="url(#arr{prefix})"/></g>')
        if caption[0]:
            w = 20 + 7 * min(28, max(len(t) for t in caption)*2)
            h = 17*len(caption)+8
            status = " pending" if not link.get("caption") else ""
            labels.append(f'<g class="cap{status}" {data}><rect x="{x-w/2}" y="{y-h/2}" width="{w}" height="{h}" rx="6"/>{text_lines(caption,x,y,13)}</g>')
            if status:
                warnings.append(f"转移 {i+1} 缺条件标题")
    chart.extend(labels)
    for idx, (n, node) in enumerate(nodes.items(), 1):
        x, y, w, h = boxes[n]
        issues = []
        if n not in reached:
            issues.append("起点不可达")
        if n not in can_finish:
            issues.append("未到结束" if children[n] else "非终点无出线")
        if n in ends and children[n]:
            issues.append("结束仍有出线")
        kind = "结束" if n in ends else "触发" if n in scope["starter_node_ids"] else NAMES.get(node["type"].lower(), "节点")
        cls = "alert" if issues else "end" if n in ends else "start" if kind == "触发" else "branch" if len(children[n]) > 1 else ""
        name = escape("".join(lines[n]))
        ident = escape(n) if n.isdecimal() and len(n) <= 4 else str(idx)
        label = f"{ident} · {kind} · {name}"
        if issues:
            warnings.append(f"{ident} {'、'.join(issues)}")
        options.append(f'<option value="{refs[n]}">{label}</option>')
        mid = y+h//2
        chart.append(f'<g id="{refs[n]}" class="node {cls}" role="button" tabindex="0" aria-label="{label}">'
                     f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="11"/>'
                     f'<text class="number" x="{x+30}" y="{mid-8}">{ident}</text>'
                     f'<text class="kind" x="{x+30}" y="{mid+9}">{kind}</text>'
                     f'{text_lines(lines[n], x+60, mid, 15)}</g>')
    chart.append("</svg>")
    warn = '<p class="warn">'+escape(" · ".join(warnings))+'</p>' if warnings else ""
    name = escape(clean(scope["name"]) or "流程")
    heading = name if prefix else "流程全图"
    section = f'<section><h2>{heading} <small>{len(nodes)} 个节点　{len(paths)} 条转移</small></h2>{warn}<div class="sheet">{"".join(chart)}</div></section>'
    return section, f'<optgroup label="{name}">{"".join(options)}</optgroup>'


def render(name, scopes, clean):
    sections, menus = zip(*(draw(s, i, clean) for i,s in enumerate(scopes)))
    title = escape(name or "服务流程")
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>{title} · 流程画布</title><style>{STYLE}</style>
<header><div class="bar"><h1>{title}</h1><label>定位节点 <select><option value="">查看全图</option>{"".join(menus)}</select></label>
<button id="zoom">放大</button></div><nav aria-label="选中节点的转移"></nav></header>
<main>{"".join(sections)}</main><script>{SCRIPT}</script></html>'''


STYLE = """
*{box-sizing:border-box}body{margin:0;color:#19304e;background:#f4f7fa;font:14px/1.5 system-ui,"Microsoft YaHei",sans-serif}
header{position:sticky;top:0;z-index:1;background:white;border-bottom:1px solid #d8e3ed;padding:14px 3%}
.bar,label,nav{display:flex;align-items:center;gap:10px;flex-wrap:wrap}h1{margin:0 auto 0 0;font-size:19px}h2{font-size:16px;margin:17px}
small{font-size:13px;color:#526883;margin-left:12px;font-weight:500}
select,button{border:1px solid #cddceb;border-radius:7px;background:#fff;color:#163d74;font:inherit;padding:6px 10px;cursor:pointer;max-width:65vw}
nav:not(:empty){margin-top:10px;max-height:24vh;overflow:auto}nav button{font-size:13px;background:#f2f7ff}
button:hover,button:focus,select:focus{border-color:#245ab5}main{padding:20px 3%}
section{border-radius:15px;background:white;border:1px solid #dbe4ee;margin:0 auto 22px;max-width:1900px;overflow:hidden}
.sheet{overflow:auto;padding:8px;background:radial-gradient(#dbe6f0 .85px,transparent 1px) 0 0/18px 18px,#f8fafc;border-top:1px solid #dbe4ee}
svg{display:block;margin:auto;max-width:max(100%,1100px);height:auto}body.raw svg{max-width:none}
polyline{fill:none;stroke:#607fa3;stroke-width:1.9;stroke-linejoin:round}.halo{stroke:#f8fafc;stroke-width:6}
text{font:600 15px system-ui,"Microsoft YaHei",sans-serif;dominant-baseline:central;fill:#162e4d}
.cap rect{fill:#e4edfc}.cap text{fill:#194c96;font-size:13px;text-anchor:middle}.pending rect,.alert rect{fill:#fff1d7}
.node{cursor:pointer}.node rect{stroke:#b9cbe0;stroke-width:1.4;fill:white}.node.branch rect{stroke:#6d97cc}
.node .number,.node .kind{text-anchor:middle;font-size:12px;fill:#436597}.node .kind{font-size:11px}
.node.start rect,.node.end rect{fill:#e1f5ef;stroke:#59a992}.node.alert rect,.warn{background:#fff3df;fill:#fff3df;color:#8a4b06;stroke:#c68637}
.warn{padding:8px 16px}.node.active rect,.node:hover rect,.node:focus rect{stroke:#225bc4;stroke-width:3}
.wire.active polyline:not(.halo){stroke:#0d55d2;stroke-width:3}.cap.active rect{fill:#2059b3}.cap.active text{fill:white}
@media(max-width:720px){header{padding:10px}h1{font-size:16px;width:100%}h2{font-size:14px}main{padding:8px}label{font-size:0;gap:0}select,button{font-size:13px}nav:not(:empty){max-height:19vh;gap:5px}nav button{text-align:left;padding:4px 8px;max-width:100%}svg{max-width:none}}
@media print{header{position:static}.sheet{overflow:visible}svg{max-width:100%}select,button,nav{display:none}}
"""

SCRIPT = """
const select=document.querySelector("select"),nav=document.querySelector("nav"),zoom=document.getElementById("zoom");
function locate(id){
  document.querySelectorAll(".active").forEach(e=>e.classList.remove("active"));
  nav.replaceChildren();select.value=id;
  if(!id){document.querySelector(".node.start,.node")?.scrollIntoView({inline:"center"});window.scrollTo(0,0);return}
  const node=document.getElementById(id);
  node.classList.add("active");
  for(const l of document.querySelectorAll(".wire,.cap")){
    if(l.dataset.from===id||l.dataset.to===id)l.classList.add("active");
  }
  for(const l of document.querySelectorAll(".wire.active")){
    const out=l.dataset.from===id,to=out?l.dataset.to:l.dataset.from;
    const target=document.getElementById(to),button=document.createElement("button");
    const edge=l.dataset.label||"";
    button.textContent=(out?"→ ":"← ")+(edge?edge+" · ":"")+target.getAttribute("aria-label");
    button.onclick=()=>locate(to);nav.append(button);
  }
  node.scrollIntoView({block:"center",inline:"center"});
}
select.onchange=()=>locate(select.value);
zoom.onclick=()=>{const raw=document.body.classList.toggle("raw");
  zoom.textContent=raw?"还原":"放大";
  document.querySelectorAll("svg").forEach(svg=>svg.setAttribute("width",svg.viewBox.baseVal.width*(raw?1.35:1)));
  if(select.value)locate(select.value)};
for(const sheet of document.querySelectorAll(".sheet")){
  const first=sheet.querySelector(".node.start")||sheet.querySelector(".node");
  if(first && sheet.scrollWidth>sheet.clientWidth){
    const d=first.getBoundingClientRect(),box=sheet.getBoundingClientRect();
    sheet.scrollLeft=d.left-box.left-(box.width-d.width)/2;
  }
}
for(const node of document.querySelectorAll(".node")){
  node.onclick=()=>locate(node.id);
  node.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();locate(node.id)}};
}
"""
