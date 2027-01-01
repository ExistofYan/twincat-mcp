const {chromium}=require('playwright'),fs=require('fs'),http=require('http'),path=require('path');
(async()=>{const sv=http.createServer((q,r)=>{const f=path.join(__dirname,decodeURIComponent(q.url.split('?')[0]));fs.readFile(f,(e,b)=>{r.writeHead(e?404:200,{'content-type':f.endsWith('js')?'text/javascript':f.endsWith('html')?'text/html':'application/json'});r.end(b)})}).listen(0);
const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']});
const OUT=process.env.LANG2=='en'?'fe':'f';const only=process.argv[2]?process.argv[2].split(',').map(Number):null,k=+process.env.K||1,m=+process.env.M||0;
const p=await b.newPage({viewport:{width:1280,height:880}});p.on('pageerror',x=>console.log('ERR',x.message));
await p.goto('http://localhost:'+sv.address().port+'/scene.html'+(process.env.LANG2=='en'?'?en':''));await p.waitForFunction('window.ready',null,{timeout:30000});fs.mkdirSync(OUT,{recursive:true});
const N=await p.evaluate('N');const t=Date.now();for(let i=0;i<N;i++){if(only?!only.includes(i):i%k!=m)continue;await p.evaluate(`draw(${i})`);await p.screenshot({path:`${OUT}/${String(i).padStart(4,'0')}.png`})}
console.log(N,Date.now()-t);await b.close();sv.close()})()
