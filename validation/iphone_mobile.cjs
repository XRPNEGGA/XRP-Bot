const {chromium,webkit}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const http=require('node:http');
const root='validation/iphone-screenshots/';
const server=http.createServer((req,res)=>{
 const name=req.url==='/'?'index.html':req.url.slice(1);
 if(!['index.html','xrp.webmanifest','xrp-icon-180.png','xrp-icon-192.png','xrp-icon-512.png'].includes(name)){res.writeHead(404);res.end();return;}
 res.setHeader('content-type',name.endsWith('.png')?'image/png':name.endsWith('.webmanifest')?'application/manifest+json':'text/html; charset=utf-8');
 res.end(fs.readFileSync('mobile_frontend/'+name));
});
const labels=['Control','Markets','Balance','Performance','Modes'];
async function layout(browser, port, width, capture){
 const page=await browser.newPage({viewport:{width,height:844},isMobile:true,hasTouch:true});
 const faults=[];page.on('pageerror',e=>faults.push(e.message));
 await page.route(url=>url.hostname==='data-api.binance.vision',r=>{
   const now=Math.floor(Date.now()/60000)*60000;
   return r.fulfill({json:Array.from({length:16},(_,i)=>[now-(15-i)*60000,0,0,0,(1.19+i*.002+(i%3)*.005).toFixed(4)])});
 });
 await page.addInitScript(()=>{
   const now=Date.now(), seconds=now/1000, market={open_time:new Date(now-200000).toISOString(),close_time:new Date(now+600000).toISOString(),yes_bid_dollars:'.56',yes_ask_dollars:'.59'};
   const chart=[{time:now-60000,bid:32,ask:35},{time:now-45000,bid:46,ask:49},{time:now-23000,bid:51,ask:54}];
   const win={ticker:'FIXTURE-XRP-UP',side:'NO',record_id:18,net:1157,cost:500,proceeds:1670,exit_fee:13,entry_fee:10,entry:35,exit_price:85,quantity:14,reason:'settlement',has_chart:true,entry_observed_at:seconds-900,exit_observed_at:seconds-20,session_id:'fixture'};
   const loss={...win,ticker:'FIXTURE-XRP-DOWN',side:'YES',record_id:17,net:-200,proceeds:309,exit_fee:9,reason:'loss_limit',exit_price:27,exit_observed_at:seconds-10};
   const position={ticker:'FIXTURE-OPEN-XRP',strategy:'Baseline',side:'YES',quantity:11,entry:35,cost:400,entry_fee:15,entry_observed_at:seconds-55,requested_amount:500,target:80,liquidation:545,unrealized:145,executable_bid:51,quote:{bid:51,ask:54,midpoint:52.5,remaining:540},current_yes:.67,chart};
   const base={cash:10320,spent:0,position:null,history:[win,loss],trade_count:2,wins:1,budget:500,limit:500,real_mode_locked:true,comparison_available:10320,realized_pnl:957,
    portfolio:{cash:10320,equity:10320,positions:0,credit:0,strategy:'Baseline',as_of:seconds,history_version:[2,2,0]},live_trade:{positions:[]}};
   let phase='standby', authenticated=false, historyKind='closed';
   window.controls=[];
   function sendFixture(reply){
     const held=phase==='managing';const active=held||phase==='active'||phase==='loading_history';
     const paper={...base,active,position:held?position:null,position_bid:held?51:null,
       worker:{phase,monitoring:active,predictions:phase==='active',execution:held,recording:held},
       live_trade:{positions:held?[position]:[]}};
     window.postMessage({type:'streamlit:render',args:{paper,snapshot:{markets:[market],fetched_at:Date.now()},
       can_view_kalshi_balance:authenticated,kalshi_balance_cents:authenticated?8220:null,
       kalshi_portfolio:authenticated?{status:'connected',as_of:seconds,reported_value:8500}:null,history_reply:reply}},'*');
   }
   window.fixturePhase=(value,auth=false)=>{phase=value;authenticated=auth;sendFixture();};
   window.addEventListener('message',e=>{
     if(e.data?.type==='streamlit:componentReady'){sendFixture();return;}
     if(e.data?.type!=='streamlit:setComponentValue')return;
     const request=e.data.value;
     if(request.read==='markets'){sendFixture();return;}
     if(request.read!=='history'){window.controls.push(request);sendFixture();return;}
     historyKind=request.kind;
     const rows=request.source==='real'?[]:historyKind==='open'?(phase==='managing'?[position]:[]):historyKind==='pending'?[]:
       historyKind==='all'?[{id:'initial',type:'opening_balance',balance_after:10000},win,loss]:[win,loss];
     sendFixture({id:request.id,result:request.source==='chart'?{chart:{...win,chart}}:{rows,next:null}});
   });
 });
 await page.goto('http://127.0.0.1:'+port);
 await page.waitForFunction(()=>document.querySelector('#balance').textContent==='$103.20');
 assert.deepEqual(await page.locator('nav button').allTextContents(),labels);
 const click=name=>page.getByRole('button',{name,exact:true}).click();
 for(const name of labels){
   await click(name);
   assert.equal(await page.locator('nav button[aria-current=page]').textContent(),name);
   assert.equal(await page.locator('#balance').textContent(),'$103.20');
   const checks=await page.evaluate(()=>({
    wide:document.documentElement.scrollWidth>innerWidth,
    color:getComputedStyle(document.body).backgroundColor,
    nav:[...document.querySelectorAll('nav button')].map(b=>{
     const cs=getComputedStyle(b);return [cs.color,cs.whiteSpace,cs.borderTopWidth,cs.backgroundColor,b.scrollWidth<=b.clientWidth];
    })
   }));
   assert.equal(checks.wide,false);assert.equal(checks.color,'rgb(11, 12, 18)');
   assert.deepEqual(checks.nav,labels.map(label=>[label===name?'rgb(0, 207, 255)':'rgb(167, 139, 250)','nowrap','0px','rgba(0, 0, 0, 0)',true]));
   if(capture){
    if(name==='Markets')await page.waitForFunction(()=>document.getElementById('chart').querySelector('polyline'));
    if(name==='Balance')await page.getByText('Total buy-in $5.00').first().waitFor();
    await page.screenshot({path:root+name.toLowerCase()+'.png',fullPage:true});
   }
 }
 await click('Control');
 await page.locator('#amount').fill('4.25');await page.locator('#limit').fill('17.00');
 assert.equal(await page.locator('#amount').getAttribute('inputmode'),'decimal');
 assert.deepEqual(await page.evaluate(()=>window.controls),[]);
 if(capture){
   await page.screenshot({path:root+'control-decimal.png'});
   await page.evaluate(()=>fixturePhase('loading_history'));await page.getByText('Loading Historical Data',{exact:true}).waitFor();
   await page.screenshot({path:root+'control-initialization.png'});
   await page.evaluate(()=>fixturePhase('active'));await page.getByText('Active · simulated trading',{exact:true}).waitFor();
   await page.screenshot({path:root+'control-active.png'});
   await page.evaluate(()=>fixturePhase('managing'));await click('Performance');
   await page.getByText('Current Trade (Live)',{exact:false}).click();
   await page.getByText('FIXTURE-OPEN-XRP',{exact:false}).first().waitFor();
   await page.screenshot({path:root+'performance-expanded.png',fullPage:true});
   await click('Watch live');
   await page.locator('#contractChart circle').first().waitFor();
   await page.screenshot({path:root+'performance-chart.png',fullPage:true});
   await click('Balance');
   for(const kind of ['Open','Pending','All','Closed']){
    await click(kind);
    if(kind==='Pending')await page.getByText('You don’t have any pending orders.').waitFor();
    else await page.locator('#portfolioRows details').first().waitFor();
    await page.screenshot({path:root+'balance-'+kind.toLowerCase()+'.png',fullPage:true});
   }
   await page.locator('#portfolioRows summary').first().click();
   await page.getByText('Gross purchase cost $4.90').first().waitFor();
   await page.screenshot({path:root+'balance-trade-details.png',fullPage:true});
   await click('Modes');
   assert(await page.locator('#viewReal').isDisabled());
   await page.evaluate(()=>fixturePhase('standby',true));
   await page.locator('#viewReal').click();
   await click('Balance');assert.equal(await page.locator('#balance').textContent(),'$82.20');
   await page.screenshot({path:root+'real-read-only-fixture.png',fullPage:true});
 }
 assert.deepEqual(faults,[]);
 await page.close();
}
server.listen(0,'127.0.0.1',async()=>{
 let chromiumBrowser, webkitBrowser;
 try{
  const port=server.address().port;
  chromiumBrowser=await chromium.launch({executablePath:process.env.XRPBOT_CHROMIUM || '/usr/bin/chromium',args:['--no-sandbox']});
  for(const width of [320,375,390,430])await layout(chromiumBrowser,port,width,width===390);
  console.log('Chromium mobile passed at 320, 375, 390 and 430 px.');
  const page=await chromiumBrowser.newPage({viewport:{width:390,height:844},isMobile:true});
  await page.goto(process.env.XRPBOT_LOCAL_STREAMLIT || 'http://localhost:18752/');
  await page.waitForFunction(()=>!!document.querySelector('link[rel="manifest"]'));
  const metadata=await page.evaluate(async()=>{
    const link=document.querySelector('link[rel="manifest"]');
    const response=await fetch(link.href);
    const icon=await fetch(document.querySelector('link[rel="apple-touch-icon"]').href);
    return {mime:response.headers.get('content-type'),manifest:await response.json(),icon:icon.ok,controller:!!navigator.serviceWorker?.controller};
  });
  assert.equal(metadata.manifest.display,'standalone');assert.equal(metadata.manifest.name,'XRP-Bot');assert(metadata.icon);
  assert.equal(metadata.controller,false);
  await page.screenshot({path:root+'streamlit-iphone-emulation.png'});
  console.log('Streamlit parent manifest and touch icon verified: '+metadata.mime);
  try{webkitBrowser=await webkit.launch();}catch(e){console.log('WebKit unavailable: '+e.message.split('\n')[0]);}
  if(webkitBrowser){await layout(webkitBrowser,port,390,false);console.log('WebKit mobile passed at 390 px.');}
 }catch(e){console.error(e);process.exitCode=1;}finally{if(webkitBrowser)await webkitBrowser.close();if(chromiumBrowser)await chromiumBrowser.close();server.close();}
});
