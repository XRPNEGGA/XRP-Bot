const { chromium, webkit } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');

const server = http.createServer((req, res) => {
  res.setHeader('Content-Type', 'text/html');
  if (req.url === '/component') return res.end(fs.readFileSync('mobile_frontend/index.html'));
  res.end(`<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
    <style>body{margin:0} iframe{display:block;border:0;width:100%}</style><div style="height:24px"></div>
    <iframe title="Dashboard" scrolling="no"></iframe>
    <script>
      const frame=document.querySelector('iframe');
      addEventListener('message',e=>{
        if(e.source===frame.contentWindow&&e.data.type==='streamlit:setFrameHeight')frame.height=e.data.height;
      });
      frame.src='/component';
    </script>`);
});

server.listen(0, '127.0.0.1', async () => {
  let browser, safari;
  const origin = 'http://127.0.0.1:' + server.address().port;
  async function open(engine, width, mobile) {
    const page = await engine.newPage({viewport:{width,height:400},isMobile:mobile,hasTouch:mobile});
    await page.goto(origin);
    const frame = page.frames().find(f => f.parentFrame());
    await frame.locator('nav button').first().waitFor();
    await page.waitForFunction(() => Math.abs(document.querySelector('iframe').getBoundingClientRect().bottom-(innerHeight-64))<2);
    return {page, frame};
  }
  async function swipe(cdp, x, from, to) {
    await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y:from}]});
    for(let step=1;step<=10;step++){
      await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x,y:Math.round(from+(to-from)*step/10)}]});
      await new Promise(resolve=>setTimeout(resolve,20));
    }
    await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  }
  async function select(frame,name){await frame.getByRole('button',{name,exact:true}).click();}
  try {
    browser=await chromium.launch({executablePath:'/usr/bin/chromium',args:['--no-sandbox']});
    for(const width of [320,375,390,430]){
      const {page,frame}=await open(browser,width,true);
      const cdp=await page.context().newCDPSession(page);
      for(const name of ['Control','Markets','Balance','Performance','Modes']){
        await select(frame,name);
        const before=await frame.locator('nav').boundingBox();
        assert.ok(before.y+before.height<=400);
        await swipe(cdp, Math.floor(width/2), Math.floor(before.y)-16, 95);
        await frame.waitForFunction(()=>document.querySelector('main').scrollTop>0);
        const top=await frame.locator('main').evaluate(el=>el.scrollTop);
        await swipe(cdp,Math.floor(width/2),95,Math.floor(before.y)-16);
        await frame.waitForFunction(y=>document.querySelector('main').scrollTop<y,top);
        assert.equal((await frame.locator('nav').boundingBox()).y,before.y);
        const overflow=await frame.evaluate(()=>[...document.querySelectorAll('html,main,main *')].filter(el=>el.getBoundingClientRect().right>innerWidth+1).map(el=>[el.id||el.className,el.getBoundingClientRect().right]));
        assert.ok(await frame.evaluate(()=>[document.documentElement,document.querySelector('main')].every(el=>el.scrollWidth<=el.clientWidth)),JSON.stringify({width,name,overflow}));
      }
      await select(frame,'Balance');
      await frame.evaluate(()=>{
        const list=document.querySelector('#portfolioRows');
        for(let i=0;i<40;i++){
          const row=document.createElement('p');row.className='row';row.textContent='Transaction '+i;list.append(row);
        }
        list.scrollIntoView({block:'start'});
      });
      const list=frame.locator('#portfolioRows');
      const bounds=await list.boundingBox();
      const outer=await frame.locator('main').evaluate(el=>el.scrollTop);
      await swipe(cdp,Math.round(bounds.x+bounds.width/2),Math.round(Math.min(bounds.y+bounds.height-15,(await frame.locator('nav').boundingBox()).y-12)),Math.round(bounds.y+25));
      await frame.waitForFunction(()=>document.querySelector('#portfolioRows').scrollTop>0);
      assert.ok(Math.abs(await frame.locator('main').evaluate(el=>el.scrollTop)-outer)<=2);
      await page.setViewportSize({width,height:470});
      await page.waitForFunction(()=>Math.abs(document.querySelector('iframe').getBoundingClientRect().bottom-(innerHeight-64))<2);
      await page.close();
    }
    const {page,frame}=await open(browser,1024,false);
    await page.mouse.move(500,150);
    await page.mouse.wheel(0,260);
    await frame.waitForFunction(()=>document.querySelector('main').scrollTop>0);
    await page.close();
    console.log('PASS touch scrolling across five views, nested history, fixed nav, viewport resize and desktop wheel');
    try {
      safari=await webkit.launch();
    } catch(error) {
      console.log('WebKit unavailable: '+error.message.split('\n')[0]);
    }
    if(safari){
      const {page:ios,frame:embedded}=await open(safari,390,true);
      for(const name of ['Control','Markets','Balance','Performance','Modes']){
        await select(embedded,name);
        assert.ok(await embedded.locator('main').evaluate(el=>el.scrollHeight>el.clientHeight&&getComputedStyle(el).overflowY==='auto'));
      }
      await ios.close();
      console.log('PASS WebKit mobile iframe scroll regions');
    }
  }catch(error){
    console.error(error);
    process.exitCode=1;
  }finally{
    await safari?.close();
    await browser?.close();
    server.close();
  }
});
