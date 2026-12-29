/* Host adapter for preinstalled BOS production modules. No vendor file is bundled or changed. */
(function(global){
 'use strict';
 function createHost(data,lang,notify){
  const items=data.entitymeta?.Items||[],byId=new Map(items.map(f=>[f.Id,f]));
  const getEntityFieldInfo=id=>byId.get(id?.entityId||id);
  const getEntityModel=()=>({getEntityFieldInfo,getEntityRootId:()=>items[0]?.Id,
   getPropertyValue:(id,k)=>getEntityFieldInfo(id)?.[k]});
  const cache=new Map(),page=new Map();
  const getLangMsg=(key,...args)=>String(lang[key]??key??'').replace(/\{(\d+)\}/g,(_,i)=>args[i]??'');
  const commonUtil={
   setUiConfigCache:(key,v)=>cache.set(key,v),getUiConfigCache:key=>cache.get(key),getDefaultLang:()=>()=>'zh_CN',getLangMsg,
   isWhiteColorBg:v=>!v||['#fff','#ffffff','white','rgb(255, 255, 255)'].includes(v.toLowerCase()),getCurrentTheme:()=>'#276ff5',fixColor:v=>v==='themeColor'?'#276ff5':v,
   mergeCommonClassNames:(...v)=>v.filter(s=>typeof s==='string'&&s).join(' '),
   getControlProps:f=>({'data-cq-node':f.Id,'data-cq-key':f.Key}),getTitleProps:(f,key,title)=>({title}),
   defaultPropsUtil:{getFieldValue:(_t,_k,value,def)=>value??def,getFieldDefaultProps:()=>undefined,getCommonDefaultProps:()=>undefined,getUIDefaultProps:()=>undefined},
   customProperties:{},customCtrlName:{},serverProperties:{},propNames:{},getSysParam:()=>({}),
   getWordCount:s=>Array.from(String(s||'')).length,
   addResizeObserve:(el,listener)=>{const ro=new ResizeObserver(entries=>entries.forEach(e=>listener(e.contentRect)));ro.observe(el);return {removeResizeObserve:()=>ro.disconnect(),disconnect:()=>ro.disconnect()}},
   memoryCacheApi:{getPageData:key=>page.get(key),setPageData:(key,v)=>page.set(key,v)},
   layoutService:{getAdaptiveLabelDirection:d=>d==='adaptive'?'h':d||'v',getMarginRight:()=>30,
    getDesignerLayoutInfo:({style})=>({style,contentContainerStyle:{}})},
  };
  return {getEntityModel,commonUtil,showMessage:notify,showConfirm:notify,invokeAction:name=>notify('依赖平台操作 '+name)}
 }

 const assetDir=new URL('.',document.currentScript.src).href;
 const copy=v=>v==null?v:JSON.parse(JSON.stringify(v));
 const read=async url=>{const res=await fetch(url,{credentials:'omit',cache:'default'});if(!res.ok)throw Error('缺少原厂资源 '+new URL(url).pathname);return res.json()};
 let loading;
 async function loadRuntime(publicBase){
  const dir=new URL(publicBase||'/public/',document.baseURI);
  if(dir.origin!==location.origin||!['file:','http:','https:'].includes(dir.protocol))throw Error('仅加载当前本机服务中的资源');
  const src=s=>new URL(s,dir).href;
  const scope=global.CQDesignerScope??={};
  global.DESIGNER_BASE_ENTRY=src('designer-base/designerBaseRemoteEntry.js');
  async function main(name,url){
   if(!global[name])await new Promise((ok,bad)=>{
    const script=document.createElement('script');script.src=url;script.onload=ok;script.onerror=()=>bad(Error(name+' 安装文件加载失败'));
    document.head.appendChild(script)
   });
   await global[name].init(scope);
   return (await global[name].get('./Main'))()
  }
  const B=await main('designer_base',global.DESIGNER_BASE_ENTRY);
  const F=await main('form_designer',src('form-designer/formRemoteEntry.js'));
  const shared=async key=>{const versions=Object.values(scope[key]||{}),item=versions.find(v=>v.loaded)||versions[0];if(!item)throw Error('设计器缺少 '+key);return (await item.get())()};
  const [R,D,K]=await Promise.all(['react','react-dom','@kdcloudjs/kdesign'].map(shared));
  return {R,D,K,B,F}
 }
 function mergeClasses(props){
  if(!props||typeof props!=='object')return '';
  const cls=[];
  for(const k of ['Direction','AlignItems','AlignContent','JustifyContent','AlignSelf','Wrap']){
   const v=props[k];if(v!=null&&/^[a-z-]+$/.test(String(v)))cls.push('nd-'+k+'-'+v)
  }
  return cls.join(' ')
 }
 function hostControls({R,K}){
  const h=R.createElement,attrs=['draggable','data-control-id','data-ctrl-type','onClick','onMouseOver','onMouseOut','onDragStart','onDragEnter','onDragOver','onDragLeave','onDrop','onDragEnd'];
  function box(p,kind){
   const f=p.field||{},style={...p.style};
   delete style._Type_;
   for(const [k,v] of Object.entries(style))if(v===false||v==null)delete style[k];
   for(const key of ['Direction','AlignItems','AlignContent','AlignSelf','JustifyContent','Overflow','Grow','Shrink','Wrap']){
    let v=p[key]??f[key];
    if(v==null||v===''||v==='default')continue;
    if(key==='Wrap')v=v===true||v==='true'?'wrap':'nowrap';
    const name=(['Direction','Wrap','Grow','Shrink'].includes(key)?'flex'+key:key[0].toLowerCase()+key.slice(1));
    if(style[name]==null)style[name]=v
   }
   if(p.Hidden||f.Hidden||f.Invisible)style.display='none';
   const props={style,className:['nd',kind,p.className].filter(Boolean).join(' '),'data-cq-key':f.Key,'data-cq-kind':f._Type_};
   for(const k of attrs)if(p[k]!=null)props[k]=p[k];
   if(f.Id&&!props['data-control-id'])props['data-control-id']=f.Id;
   return props
  }
  function FlexPanel(p){return h('div',box(p,'nd-flex'),p.children)}
  function FieldsetPanel(p){
   const ref=R.useRef(null),[width,setWidth]=R.useState(0);
   R.useLayoutEffect(()=>{
    const obs=new ResizeObserver(e=>setWidth(e[0].contentRect.width));obs.observe(ref.current);
    return ()=>obs.disconnect()
   },[]);
   const horizontal=R.Children.toArray(p.children).some(c=>c?.props?.field?.LabelDirection==='h');
   const step=(horizontal?286:230)+30;
   const n=width<2*step-30?1:width<=3*step-30?2:width<=6*step-30?Math.ceil(width/step)-1:6;
   return h('div',{...box(p,'nd-fieldset'),ref},R.Children.map(p.children,c=>{
    if(!c)return null;
    const field=c.props?.field;
    const style={width:100/n+'%',minWidth:0};
    const adjusted=field&&p.getDivStyle?.({field,itemHW:286,itemVW:230,fullWidthPercent:100*(n-1)/n,divstyle:style});
    return h('div',{className:'nd-field-slot',style:adjusted||style},c)
   }),p.addFieldControl)
  }
  function Toolbar(p){return h('div',box(p,'nd-toolbar'),p.children)}
  function ToolbarItem(p){
   const menu=p.dropDownItems?.length||p.field?.DropdownItems?.length;
   return h('button',{...box(p,'nd-tool'),type:'button'},p.title||p.field?.Name,menu?h('span',{className:'nd-chevron'},'⌄'):null)
  }
  function FieldItem(p){
   const opt=box(p,'nd-field'+(p.labelDirection==='h'?' nd-horizontal':''));
   if(p.getField)opt.ref=p.getField;
   return h('div',opt,p.showTitle!==false&&h('div',{className:'nd-caption',style:p.labelStyle},p.labelText,p.mustInput&&h('span',null,'*')),
    h('div',{className:'nd-entry',style:p.contentContainerStyle},p.children))
  }
  function Text(p){return h(K.Input,{readOnly:true,tabIndex:-1,placeholder:p.placeholder||'',bordered:false,'aria-label':p.field?.Name})}
  function BaseData(p){return h('div',{className:'nd-lookup'},h(Text,p),h(K.Icon,{type:'search'}))}
  function Attachment(p){return h('div',box(p,'nd-attachment'),h('span',null,'支持ctrl+v粘贴截图'),h('div',null,'点击或拖拽上传'))}
  function Button(p){return h('div',box(p,'nd-button'),h(K.Button,{type:'primary'},p.title||p.Name||p.field?.Name||p.children))}
  function Label(p){return h('div',box(p,'nd-label'),p.children||p.Name||p.field?.Name)}
  function Tabs(p){return h('div',box(p,'nd-tabs'),p.children)}
  function TabPanel(p){return h('div',box(p,'nd-tabpanel'),p.children)}
  function BillList(p){return h('div',box(p,'nd-list'),h('div',{className:'nd-list-nav'},p.rendToolbar?.()),p.rendPanel?.()||p.children)}
  function CardRowPanel(p){return h('div',box(p,'nd-card-row'),p.children)}
  function QpTabs(p){
   const [idx,set]=R.useState(p.activeKey||0),nodes=R.Children.toArray(p.children);
   return h('div',{className:'nd-qp'},h('div',{className:'nd-list-nav'},nodes.map((t,i)=>h('button',{type:'button',key:i,onClick:()=>set(i),'aria-pressed':idx===i},t.props.title))),nodes[idx])
  }
  function CommonFilterGrid(p){return h('div',{className:'nd-filter'},p.left,p.right)}
  function FontIcon(p){
   const symbol={first:'⇤',previous:'‹',next:'›',last:'⇥'}[p.field?.OperationKey];
   return h('span',box(p,'nd-symbol'),symbol||p.field?.Name)
  }
  function Image(p){return h('div',box(p,'nd-image'),p.field?.Name)}
  function CheckBox(p){return h(K.Checkbox,{checked:!!p.value,disabled:true})}
  function Select(p){return h(K.Select,{style:{width:'100%'},disabled:true,placeholder:p.placeholder||''})}
  function Radio(p){return h(K.Radio,{checked:!!p.value,disabled:true})}
  function Suffix(p){return h('span',{style:p.style},p.content)}
  function Listbox(p){
   const rows=p.items?.toJS?.()||p.items||[];
   return h('div',box(p,'nd-listbox'),p.children||rows.map((v,i)=>h('div',{key:i},v.content||v.name||v.Name||v.text)))
  }
  function GridContainerAp(p){return h('div',box(p,'nd-grid'),p.children||p.field?.Name)}
  function FloatMenu(p){return h('div',box(p,'nd-float'),p.children)}
  function FloatMenuItem(p){return h('div',box(p,'nd-float-item'),p.text||p.field?.Name)}
  function TreeMenu(p){
   const rows=p.childNodes?.toJS?.()||p.childNodes;
   const group=nodes=>Array.isArray(nodes)?h('ul',null,nodes.map((n,i)=>h('li',{key:n.id||i},n.text||n.name,group(n.children)))):null;
   return h('div',box(p,'nd-tree'),group(rows)||p.children||p.field?.Name)
  }
  return {CheckBox,Select,Radio,Suffix,Listbox,F7SelectedList:Listbox,GridContainerAp,FloatMenu,FloatMenuItem,FloatMenuPanel:FloatMenu,TreeMenu,
   AdminDivisionAp:BaseData,CityAp:BaseData,Stepper:Text,TimeRangeField:Text,DateRangeField:Text,SplitContainer:FlexPanel,SplitPanel:FlexPanel,
   BillList,CardRowPanel,FontIcon,Image,QpTabs,QpTabPanel:TabPanel,CommonFilterGrid,FlexPanel,FieldsetPanel,Toolbar,ToolbarItem,FieldItem,Text,BaseData,Attachment,Button,Label,Tabs,TabPanel,
   MulLangText:Text,Number:Text,LargeText:Text,TextArea:Text,Time:Text,DatePicker:Text,ComboBox:BaseData,
   AdvCon:FlexPanel,AdvConChildPanel:FlexPanel}
 }
 async function open(el,opts={}){
  const key=opts.key||'bos_billtpl',part=opts.part||'';
  const data=copy(opts.data||((await read(assetDir+'native-templates.json'))[key]?.[part]));
  if(!data?.formmeta?.Items?.length)throw Error('缺少可挂载的表单定义');
  const model=data.modelType||data.formmeta.ModelType;
  if(!/^(?:DynamicForm|BillForm|BaseForm|ReportForm|BillListCardView|MobileBillForm|MobileList)Model$/.test(model))throw Error('没有匹配的原厂设计模型');
  data.modelType=data.formmeta.ModelType=model;data.language||='zh_CN';data.entitytree||=[];
  const [runtime,meta,lang]=await Promise.all([
   loading??=loadRuntime(opts.publicBase),
   opts.meta||read(assetDir+'native-meta-'+model+'.json'),
   opts.lang||read(new URL('/public/lang/zh_CN.json',document.baseURI).href)
  ]);
  const {R,D,F}=runtime,host=createHost(data,lang,s=>opts.onNotice?.(String(s)));
  host.commonUtil.mergeCommonClassNames=mergeClasses;
  let api,latest=data;
  const getData=()=>copy(api?.getDataRef?.()||latest);
  el.classList.add('native-host');
  // Three legacy templates reference controls that the installed model no longer declares.
  // Preserve the node and its existing values. Do not invent an editor or a default value.
  const modelMeta=copy(meta);
  const types=new Set(modelMeta.Categories.flatMap(c=>(c.ElementTypes||[]).map(t=>t.Id)));
  const missing=[];
  for(const row of data.formmeta.Items){
   const id=row._Type_;
   if(!['GridContainerAp','ListboxAp'].includes(id)||types.has(id))continue;
   types.add(id);missing.push({Id:id,Name:row.Name||id,Properties:[]})
  }
  if(missing.length){
   modelMeta.Categories.push({Id:'LegacyTemplateControls',Name:'模板保留控件',Visible:false,ElementTypes:missing});
   opts.onNotice?.('本机模型缺少 '+missing.map(x=>x.Id).join('、')+' 的属性定义，仅保留模板内容。')
  }
  // The BOS host edits dynamic form fields together with entity metadata.
  const isDataWithMetaMode=model==='DynamicFormModel'&&Array.isArray(data.entitymeta?.Items);
  const props={...host,data,isDataWithMetaMode,mode:opts.mode==='custom'?'custom':'normal',meta:modelMeta,baseControl:hostControls(runtime),onApi:v=>{api=v},
   onRootPanelMount:()=>opts.onReady?.(),onData:(v,event)=>{latest=v;opts.onChange?.(copy(v),event)},
   invokeSaveAction:()=>opts.onSave?.(getData())};
  D.render(R.createElement(F.FormDesigner,props),el);
  // FormDesigner signals readiness from a React effect, which can follow the first paint.
  const until=performance.now()+3500;
  while(!api&&!el.innerText.includes('view has an error:')&&performance.now()<until)await new Promise(r=>setTimeout(r,16));
  await new Promise(r=>requestAnimationFrame(r));
  if(!api||el.innerText.includes('view has an error:')){
   const desc=el.innerText.match(/[^\n]*view has an error:[^\n]*/)?.[0];
   D.unmountComponentAtNode(el);throw Error(desc||'原厂设计器没有返回操作接口')
  }
  function shortcut(e){
   if(opts.onSave&&(e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='s'){
    e.preventDefault();e.stopPropagation();document.activeElement?.blur();queueMicrotask(()=>opts.onSave(getData()))
   }
  }
  document.addEventListener('keydown',shortcut,true);
  return {getData,getApi:()=>api,dispose:()=>{document.removeEventListener('keydown',shortcut,true);D.unmountComponentAtNode(el);el.classList.remove('native-host')}}
 }
 global.CQNativeDesigner={open,loadRuntime,createHost}
})(window);
