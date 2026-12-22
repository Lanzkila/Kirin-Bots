'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {STORAGE_KEY,GROUPS,DEFAULTS,normalize,createStore}=require('../ui/settings-preferences.js');
function memoryStorage(seed={}){const values=new Map(Object.entries(seed));return{getItem(k){return values.has(k)?values.get(k):null;},setItem(k,v){values.set(k,String(v));},removeItem(k){values.delete(k);}};}
test('Desktop preferences expose Android categories without Backup & Restore',()=>{
 assert.deepEqual(Object.keys(GROUPS).sort(),['advanced','general','language','network','notifications','performance','privacy','theme'].sort());
 assert.equal(Object.keys(DEFAULTS).length,31);assert.equal(DEFAULTS.theme_mode,'SYSTEM');
});
test('normalization accepts only known keys and valid option values',()=>{
 const x=normalize({auto_reconnect:false,refresh_interval:'60 seconds',theme_mode:'LIGHT',retry_attempts:'999',experimental_features:'yes',unknown_option:true});
 assert.equal(x.auto_reconnect,false);assert.equal(x.refresh_interval,'60 seconds');assert.equal(x.theme_mode,'LIGHT');assert.equal(x.retry_attempts,'3');assert.equal(x.experimental_features,false);assert.equal(Object.hasOwn(x,'unknown_option'),false);
});
test('store persists validated changes and reads them after recreation',()=>{
 const storage=memoryStorage(),a=createStore(storage);assert.equal(a.set('auto_reconnect',false),true);assert.equal(a.set('app_language','Bahasa Melayu'),true);assert.equal(a.set('theme_mode','DARK'),true);assert.equal(a.set('retry_attempts','99'),false);
 const b=createStore(storage);assert.equal(b.get('auto_reconnect'),false);assert.equal(b.get('app_language'),'Bahasa Melayu');assert.equal(b.get('theme_mode'),'DARK');assert.equal(b.get('retry_attempts'),'3');
});
test('corrupt preference data falls back to safe defaults',()=>{
 const s=createStore(memoryStorage({[STORAGE_KEY]:'{broken json'}));assert.equal(s.get('hide_sensitive_information'),true);assert.equal(s.get('debug_mode'),false);assert.equal(s.get('theme_mode'),'SYSTEM');
});
test('reset clears only the preference namespace and restores defaults',()=>{
 const storage=memoryStorage({unrelated:'keep'}),s=createStore(storage);s.set('data_saver',true);assert.equal(s.reset(),true);assert.equal(s.get('data_saver'),false);assert.equal(storage.getItem('unrelated'),'keep');assert.equal(storage.getItem(STORAGE_KEY),null);
});
test('storage failures do not crash preference reads or writes',()=>{
 const broken={getItem(){throw Error('blocked');},setItem(){throw Error('blocked');},removeItem(){throw Error('blocked');}},s=createStore(broken);assert.equal(s.get('auto_start_bot'),false);assert.equal(s.set('auto_start_bot',true),false);assert.equal(s.get('auto_start_bot'),true);assert.equal(s.reset(),false);
});
