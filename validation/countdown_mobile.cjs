const {chromium,webkit}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const http=require('node:http');
const dir=process.argv[2]||'validation/countdown-screenshots';
const frames=process.env.XRPBOT_FRAMES;
if(frames)fs.mkdirSync(frames,{recursive:true});
fs.mkdirSync(dir,{recursive:true});
const server=http.createServer((req,res)=>{
 res.setHeader('Content-Type','text/html; charset=utf-8');
 res.end(fs.readFileSync('mobile_frontend/index.html'));
});
const labels=['Control','Markets','Balance','Performance','Modes'];
async function exercise(browser,origin,width,capture){
 const page=await browser.newPage({viewport:{width,height:844},isMobile:true,hasTouch:true});
 const errors=[], sockets=[], controls=[], marketRequests=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.routeWebSocket('wss://data-stream.binance.vision/ws/xrpusdt@aggTrade',ws=>sockets.push(ws));
 await page.route(url=>url.hostname==='data-api.binance.vision',route=>{
   const now=Math.floor(Date.now()/60000)*60000;
   if(route.request().url().includes('klines'))return route.fulfill({json:[[now-120000,0,0,0,1.25],[now-60000,0,0,0,1.26],[now,0,0,0,9.99]]});
   return route.fulfill({json:[]});
 });
 await page.exposeFunction('recordFixtureMessage',value=>{
  if(value.read==='markets')marketRequests.push(value.visible);
  else if(!value.read)controls.push(value);
 });
 await page.addInitScript(()=>{
   window.fixturePhase=(phase,duration=2700,remaining=1968,positions=[])=>{
    const time=Date.now()/1000;
    const elapsed=duration-remaining;
    const countdown=phase?{phase,server_time:time,duration,remaining,markets:duration/900,market_index:1,
      actual_start:time-elapsed,expires:time+remaining,scheduled_start:time+400}:null;
    window.postMessage({type:'streamlit:render',args:{paper:{cash:10000,budget:500,limit:500,comparison_available:10000,
       trade_count:0,spent:0,portfolio:{cash:10000,equity:10000,positions:0,credit:0},
       live_trade:{positions},worker:{phase:phase||'standby'},countdown,real_mode_locked:true}}},'*');
   };
   window.addEventListener('message',e=>{
     if(e.data?.type==='streamlit:componentReady')fixturePhase();
     if(e.data?.type==='streamlit:setComponentValue')recordFixtureMessage(e.data.value);
   });
 });
 await page.goto(origin);
 await page.waitForFunction(()=>document.querySelector('#balance').textContent==='$100.00');
 assert.deepEqual(await page.locator('nav button').allTextContents(),labels);
 assert.equal(sockets.length,0);
 async function shot(name){if(capture)await page.screenshot({path:dir+'/'+name+'.png',fullPage:true});}
 async function state(phase,title,duration,remaining){
   await page.evaluate(([p,d,r])=>fixturePhase(p,d,r),[phase,duration,remaining]);
   await page.waitForFunction(t=>document.querySelector('#status').textContent===t,title);
 }
 await shot('control-standby');
 await state('initializing','Initializing',2700,2700);
 assert.equal(await page.locator('#sessionTime').textContent(),'45:00');
 await shot('control-initializing');
 await state('ready','Ready',2700,2700);
 assert.equal(await page.locator('#sessionMarket').textContent(),'Timer paused');
 await shot('control-ready');
 await state('active','Active',2700,1968);
 assert.equal(await page.locator('#sessionTime').textContent(),'32:48');
 assert.equal(await page.locator('#sessionMarket').textContent(),'1 of 3 markets');
 await shot('control-active');
 await state('active','Active',172800,172800);
 assert.equal(await page.locator('#sessionTime').textContent(),'48:00:00');
 await shot('control-long');
 await state('stopping','Stopping',2700,0);
 assert.equal(await page.locator('#sessionMarket').textContent(),'Resolving open position');
 await shot('control-stopping');
 await page.evaluate(()=>{clockReceived=performance.now()-13000;renderCountdown();});
 assert.equal(await page.locator('#status').textContent(),'Unavailable');
 await page.getByRole('button',{name:'Markets',exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector('#Markets').hidden);
 for(let i=0;i<40&&sockets.length<1;i++)await new Promise(resolve=>setTimeout(resolve,50));
 assert.equal(sockets.length,1);
 const now=Date.now();
 for(let i=0;i<16;i++)sockets[0].send(JSON.stringify({s:'XRPUSDT',a:i+1,p:String(1.251+i*.0005),T:now-4000+i*240}));
 await page.waitForFunction(()=>document.querySelector('#price').textContent==='$1.2585');
 assert.match(await page.locator('#marketHead text').textContent(),/1\.2585/);
 await page.waitForFunction(()=>document.querySelector('#change').textContent.includes('0.80%'));
 assert.equal(await page.locator('#priceLive').isVisible(),true);
 assert.equal(await page.getByRole('button',{name:/^(pause|resume|play)$/i}).count(),0);
 await shot('markets-live');
 if(capture&&frames){
   for(let i=0;i<9;i++){
     const spot=(1.2585+Math.sin(i*.9)*.0018).toFixed(4);
     sockets[0].send(JSON.stringify({s:'XRPUSDT',a:30+i,p:spot,T:Date.now()-5}));
     await page.waitForFunction(value=>document.querySelector('#price').textContent==='$'+value,spot);
     await page.waitForTimeout(220);
     await page.locator('#chart').screenshot({path:frames+'/'+i+'.png'});
   }
 }
 // A corrupt/future tick must not move the last genuine price.
 sockets[0].send(JSON.stringify({s:'XRPUSDT',a:900,p:'7',T:now+60000}));
 const label=await page.locator('#marketHead rect').boundingBox();
 assert(label.x+label.width<=width);
 assert.notEqual(await page.locator('#price').textContent(),'$7.0000');
 await page.evaluate(()=>{prices.at(-1).source=Date.now()-13000;paintPrice();});
 assert.equal(await page.locator('#priceLive').isVisible(),false);
 await shot('markets-stale');
 sockets[0].close();
 for(let i=0;i<70&&sockets.length<2;i++)await new Promise(resolve=>setTimeout(resolve,50));
 assert.equal(sockets.length,2);
 const burst=await page.evaluate(()=>{
   const now=Date.now();
   for(let i=0;i<350;i++)collectPrice(pricePoint({p:'1.25',T:now,a:2000+i},now));
   return prices.length;
 });
 assert.equal(burst,300);
 if(capture){
   const cdp=await page.context().newCDPSession(page);
   const heap=(await cdp.send('Runtime.getHeapUsage')).usedSize;
   console.log('390px fixture capped at '+burst+' genuine-format records, browser JS used heap '+heap+' bytes.');
 }
 await page.getByRole('button',{name:'Balance',exact:true}).click();await shot('balance');
 assert.equal(await page.evaluate(()=>priceSocket===null&&prices.length===0&&pricePoll===null),true);
 await page.getByRole('button',{name:'Performance',exact:true}).click();await shot('performance');
 await page.getByRole('button',{name:'Modes',exact:true}).click();await shot('modes');
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 await page.reload();
 await page.waitForFunction(()=>document.querySelector('nav [aria-current=page]').textContent==='Modes');
 assert.equal(controls.length,0);
 assert(marketRequests.includes(true)&&marketRequests.includes(false));
 assert.deepEqual(errors,[]);
 await page.close();
}
server.listen(0,'127.0.0.1',async()=>{
 let browser;
 try{
  const origin='http://127.0.0.1:'+server.address().port;
  browser=await chromium.launch({executablePath:process.env.XRPBOT_CHROMIUM||'/usr/bin/chromium',args:['--no-sandbox']});
  for(const width of [320,375,390,430])await exercise(browser,origin,width,width===390);
  console.log('Chromium mobile countdown and stream lifecycle passed at 320, 375, 390 and 430 px.');
  await browser.close();browser=null;
  try{browser=await webkit.launch();}catch(error){console.log('WebKit unavailable: '+error.message.split('\n')[0]);}
  if(browser){await exercise(browser,origin,390,false);console.log('WebKit fixture passed.');}
 }catch(e){console.error(e);process.exitCode=1;}finally{if(browser)await browser.close();server.close();}
});
