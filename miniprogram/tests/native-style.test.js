const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
test('MINI-13 shared custom button class covers every native page action',()=>{
 for(const name of ['device','resources','jobs','settings']){
  const source=fs.readFileSync(path.join(__dirname,'../src/pages',name,'index.wxml'),'utf8');
  for(const tag of source.matchAll(/<button\b([^>]*)>/g))assert.match(tag[1],/class="[^"]*\bflux-button\b/,name+' action lacks shared native style');
 }
});
