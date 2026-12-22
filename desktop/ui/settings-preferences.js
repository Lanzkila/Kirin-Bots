'use strict';
(function registerSettingsPreferences(root,factory){
 const api=factory();
 if(typeof module==='object'&&module.exports)module.exports=api;
 if(root)root.KirinSettingsPreferences=api;
})(typeof globalThis==='object'?globalThis:this,function createSettingsPreferences(){
 const STORAGE_KEY='kirin.desktop.settings.v1';
 const GROUPS=Object.freeze({
 general:Object.freeze([
 {key:'auto_start_bot',title:'Start bot automatically',summary:'Preference only; automatic bot launch is not connected yet.',type:'toggle',defaultValue:false},
 {key:'auto_reconnect',title:'Auto reconnect',summary:'Preference only; reconnect behavior remains controlled by the bot runtime.',type:'toggle',defaultValue:true},
 {key:'keep_screen_awake',title:'Keep screen awake',summary:'Windows power management is not controlled by this preference.',type:'toggle',defaultValue:false},
 {key:'confirm_before_stop',title:'Confirm before stopping bot',summary:'Saved preference; the stop flow does not read this value yet.',type:'toggle',defaultValue:true},
 {key:'refresh_interval',title:'Refresh interval',summary:'Preferred dashboard interval; current status polling remains unchanged.',type:'select',defaultValue:'30 seconds',options:['10 seconds','30 seconds','60 seconds']}
 ]),
 language:Object.freeze([{key:'app_language',title:'App language',summary:'Saved preference; full interface translations are not connected yet.',type:'select',defaultValue:'System Default',options:['System Default','English','Bahasa Melayu']}]),
 theme:Object.freeze([{key:'theme_mode',title:'Appearance',summary:'Applies immediately to the Desktop interface.',type:'choice',defaultValue:'SYSTEM',options:[{value:'SYSTEM',title:'System default',summary:'Follow Windows appearance.'},{value:'LIGHT',title:'Light',summary:'Use a bright interface.'},{value:'DARK',title:'Dark',summary:'Use the dark interface.'}]}]),
 notifications:Object.freeze([
 {key:'notify_bot_status',title:'Bot online / offline',summary:'Saved preference for future event notifications.',type:'toggle',defaultValue:true},
 {key:'notify_connection_errors',title:'Connection errors',summary:'Saved preference for future event notifications.',type:'toggle',defaultValue:true},
 {key:'notify_download_complete',title:'Download completed',summary:'Saved preference for future event notifications.',type:'toggle',defaultValue:true},
 {key:'notify_live_stream',title:'Live stream events',summary:'Saved preference for future event notifications.',type:'toggle',defaultValue:false},
 {key:'notification_sound',title:'Notification sound',summary:'Saved preference for future event notifications.',type:'toggle',defaultValue:true},
 {key:'notification_vibration',title:'Vibration',summary:'Saved preference for future event notifications.',type:'toggle',defaultValue:true}
 ]),
 network:Object.freeze([
 {key:'connection_timeout',title:'Connection timeout',summary:'Preferred for future compatible tasks; not wired to HTTP clients yet.',type:'select',defaultValue:'30 seconds',options:['15 seconds','30 seconds','60 seconds','120 seconds']},
 {key:'retry_attempts',title:'Retry attempts',summary:'Preferred retry count; current runtime policies remain unchanged.',type:'select',defaultValue:'3',options:['0','1','2','3','5']},
 {key:'retry_delay',title:'Retry delay',summary:'Preferred delay for future tasks; not wired yet.',type:'select',defaultValue:'3 seconds',options:['1 second','3 seconds','5 seconds','10 seconds']},
 {key:'wifi_only',title:'Wi-Fi only',summary:'Desktop network enforcement is not connected to this preference.',type:'toggle',defaultValue:false},
 {key:'data_saver',title:'Data saver',summary:'Saved preference; bandwidth policy is not connected yet.',type:'toggle',defaultValue:false}
 ]),
 performance:Object.freeze([
 {key:'background_processing',title:'Background processing',summary:'Saved preference; process lifecycle is managed by the Desktop controller.',type:'toggle',defaultValue:true},
 {key:'max_concurrent_downloads',title:'Maximum concurrent downloads',summary:'Preferred limit; not applied to the runtime queue yet.',type:'select',defaultValue:'2',options:['1','2','3','4','5']},
 {key:'battery_mode',title:'Battery preference',summary:'Saved preference for future runtime tuning.',type:'select',defaultValue:'Balanced',options:['Battery Saver','Balanced','Performance']},
 {key:'memory_monitor',title:'Memory monitor',summary:'Saved preference; live resource monitoring is not connected yet.',type:'toggle',defaultValue:false},
 {key:'cpu_monitor',title:'CPU monitor',summary:'Saved preference; live resource monitoring is not connected yet.',type:'toggle',defaultValue:false}
 ]),
 privacy:Object.freeze([
 {key:'hide_sensitive_information',title:'Hide sensitive information',summary:'Saved preference; credential stores stay protected independently.',type:'toggle',defaultValue:true},
 {key:'mask_tokens_in_logs',title:'Mask tokens in logs',summary:'Saved preference; runtime log masking is not configurable yet.',type:'toggle',defaultValue:true},
 {key:'auto_lock_settings',title:'Auto-lock settings',summary:'Saved preference; app lock integration is not connected yet.',type:'toggle',defaultValue:false},
 {key:'confirm_data_deletion',title:'Confirm before deleting data',summary:'Saved preference for future destructive actions.',type:'toggle',defaultValue:true}
 ]),
 advanced:Object.freeze([
 {key:'debug_mode',title:'Debug mode',summary:'Saved preference; runtime debug verbosity is not changed yet.',type:'toggle',defaultValue:false},
 {key:'log_level',title:'Log level',summary:'Preferred diagnostic level for a future configurable logger.',type:'select',defaultValue:'Info',options:['Error','Warning','Info','Debug']},
 {key:'log_retention',title:'Log retention',summary:'Preferred history retention for a future configurable logger.',type:'select',defaultValue:'7 days',options:['1 day','3 days','7 days','14 days']},
 {key:'experimental_features',title:'Experimental features',summary:'Saved preference; experimental features remain disabled unless implemented.',type:'toggle',defaultValue:false}
 ])
 });
 const DEFAULTS=Object.freeze(Object.fromEntries(Object.values(GROUPS).flatMap(g=>g.map(x=>[x.key,x.defaultValue]))));
 const DEFINITIONS=Object.freeze(Object.fromEntries(Object.values(GROUPS).flatMap(g=>g.map(x=>[x.key,x]))));
 function validValue(key,value){const d=DEFINITIONS[key];if(!d)return false;if(d.type==='toggle')return typeof value==='boolean';if(d.type==='choice')return d.options.some(x=>x.value===value);return typeof value==='string'&&d.options.includes(value);}
 function normalize(value){const out={...DEFAULTS};if(!value||typeof value!=='object'||Array.isArray(value))return out;for(const [key,v] of Object.entries(value))if(validValue(key,v))out[key]=v;return out;}
 function createStore(storage){
  let values={...DEFAULTS},loaded=false;
  function read(){if(loaded)return {...values};loaded=true;try{const raw=storage?.getItem(STORAGE_KEY);if(raw)values=normalize(JSON.parse(raw));}catch{values={...DEFAULTS};}return {...values};}
  function persist(){try{storage?.setItem(STORAGE_KEY,JSON.stringify(values));return Boolean(storage);}catch{return false;}}
  return Object.freeze({
   get(key){const all=read();return Object.prototype.hasOwnProperty.call(DEFAULTS,key)?all[key]:undefined;},
   all(){return read();},
   set(key,value){read();if(!validValue(key,value))return false;values[key]=value;return persist();},
   reset(){read();values={...DEFAULTS};try{storage?.removeItem(STORAGE_KEY);return Boolean(storage);}catch{return false;}}
  });
 }
 function node(doc,tag,cls,text){const el=doc.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=text;return el;}
 function renderGroup(doc,container,key,store,onChange){
  const definitions=GROUPS[key];if(!container||!definitions)return false;const fragment=doc.createDocumentFragment();
  for(const d of definitions){
   const row=node(doc,'div',d.type==='choice'?'settings-pref-choice':'settings-pref-row');
   const copy=node(doc,'div','settings-pref-copy');copy.append(node(doc,'strong','settings-pref-title',d.title),node(doc,'small','settings-pref-summary',d.summary));row.append(copy);
   if(d.type==='toggle'){
    const label=node(doc,'label','settings-toggle'),input=node(doc,'input','settings-toggle-input');input.type='checkbox';input.checked=Boolean(store.get(d.key));input.id='settings-pref-'+d.key;input.setAttribute('aria-label',d.title);
    const track=node(doc,'span','settings-toggle-track');track.setAttribute('aria-hidden','true');label.htmlFor=input.id;label.append(input,track);input.addEventListener('change',()=>onChange(d.key,input.checked));row.append(label);
   }else if(d.type==='select'){
    const label=node(doc,'label','settings-pref-select-wrap'),select=node(doc,'select','settings-pref-select');select.id='settings-pref-'+d.key;select.setAttribute('aria-label',d.title);
    for(const v of d.options){const opt=node(doc,'option','',v);opt.value=v;select.append(opt);}select.value=store.get(d.key);select.addEventListener('change',()=>onChange(d.key,select.value));label.append(select);row.append(label);
   }else{
    const choices=node(doc,'div','settings-theme-options');
    for(const opt of d.options){const label=node(doc,'label','settings-theme-option'),input=node(doc,'input','settings-theme-radio');input.type='radio';input.name='desktop-theme-mode';input.value=opt.value;input.checked=store.get(d.key)===opt.value;input.id='settings-theme-'+opt.value.toLowerCase();input.setAttribute('aria-label',opt.title);
     const detail=node(doc,'span','settings-theme-copy');detail.append(node(doc,'strong','',opt.title),node(doc,'small','',opt.summary));label.htmlFor=input.id;label.append(input,detail);input.addEventListener('change',()=>{if(input.checked)onChange(d.key,input.value);});choices.append(label);
    }row.append(choices);
   }fragment.append(row);
  }container.replaceChildren(fragment);return true;
 }
 return Object.freeze({STORAGE_KEY,GROUPS,DEFAULTS,normalize,createStore,renderGroup});
});
