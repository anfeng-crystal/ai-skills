/** Run in the browser's page context, on one visible service-flow diagram. */
export function inspectCanvas() {
  const visible = e => e.clientWidth > 0 && e.clientHeight > 0;
  const docs = [document, ...[...document.querySelectorAll('iframe')].filter(visible)
    .map(frame => frame.contentDocument).filter(Boolean)];
  const diagrams = docs.flatMap(doc => [...doc.querySelectorAll('.diagram')]).filter(visible);
  if (diagrams.length !== 1) throw new Error('请定位到一个可见的服务流程画布后再检查');
  const elements = [...diagrams[0].children].filter(el => el.getClientRects().length);
  const rect = el => el.getBoundingClientRect();
  const hits = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const nodes = elements.filter(el => el.matches('.node')).map(el => ({id: el.id, el, box: rect(el)}));
  if (!nodes.length || nodes.some(n => !n.id) || new Set(nodes.map(n => n.id)).size !== nodes.length)
    throw new Error('未找到可唯一识别的流程节点');
  const nearest = el => {
    const {x,y,width,height} = rect(el), cx = x+width/2, cy = y+height/2;
    const matches = nodes.filter(({box:b}) => Math.hypot(Math.max(b.left-cx, cx-b.right, 0),
      Math.max(b.top-cy, cy-b.bottom, 0)) < 10);
    if (matches.length !== 1) throw new Error('无法唯一确定箭头或起点的归属，请人工确认');
    return matches[0].id;
  };
  const edges = [], boxes = [...nodes], issues = [];
  let segments = [], target;
  const unknown = () => { throw new Error('连线结构不完整或版本不兼容，请逐线核验'); };
  // The platform draws each transition as borders, then its arrow, start and optional caption.
  for (const el of elements) {
    if (el.matches('.line')) {
      const b = rect(el), s = el.ownerDocument.defaultView.getComputedStyle(el);
      const w = parseFloat(s.borderLeftWidth), h = parseFloat(s.borderTopWidth);
      if (!!w === !!h || target) unknown();
      segments.push({left:b.left,top:b.top,right:w ? b.left+w*b.width/el.offsetWidth : b.right,
        bottom:h ? b.top+h*b.height/el.offsetHeight : b.bottom});
    } else if (el.matches('.arrow')) {
      if (target || !segments.length) unknown();
      target = nearest(el);
    } else if (el.matches('.start-point')) {
      if (!target) unknown();
      edges.push({source:nearest(el),target,segments});
      segments = [];
      target = undefined;
    } else if (el.matches('.annotation')) {
      const owner = edges.at(-1);
      if (!owner || owner.caption || segments.length) unknown();
      owner.caption = {id:'label#'+edges.length,el,box:rect(el),owner};
      boxes.push(owner.caption);
    }
  }
  if (segments.length || target || (nodes.length > 1 && !edges.length)) unknown();
  for (const [i,a] of boxes.entries()) {
    const t = a.el.querySelector('.title,pre');
    if (t?.clientWidth && (t.scrollWidth > t.clientWidth+1 || t.scrollHeight > t.clientHeight+1))
      issues.push({kind:'textClipped',id:a.id});
    for (const b of boxes.slice(0,i))
      if (hits(a.box,b.box)) issues.push({kind:'overlap',id:a.id,other:b.id});
    for (const edge of edges) {
      if (a.owner === edge || (!a.owner && [edge.source,edge.target].includes(a.id))) continue;
      if (edge.segments.some(line => hits(line,a.box))) issues.push({
        kind:a.owner ? 'lineThroughOtherLabel' : 'lineThroughNode',
        source:edge.source,target:edge.target,id:a.id,
        ...(a.owner ? {labelSource:a.owner.source,labelTarget:a.owner.target} : {})
      });
    }
  }
  return {nodes:nodes.length,links:edges.length,captions:boxes.length-nodes.length,
    segments:edges.reduce((sum,e) => sum+e.segments.length,0),issues};
}
