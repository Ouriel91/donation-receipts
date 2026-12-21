const path=require('path'),assert=require('assert')
const {chromium}=require('playwright-core')
let step='launch'
;(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true})
 try {
 for(const width of [1440,390]){
  const p=await browser.newPage({locale:'he-IL',viewport:{width,height:910}})
  p.setDefaultTimeout(18000)
  let errors=0
  p.on('pageerror',e=>{errors++;console.log(e.stack.slice(0,270))})
  const status={accounts:['one','two'],enabled:false,time:'09:00',conflict:true,run:{status:'partial',problems:{one:'mailbox_mismatch'}}}
  const calls=[]
  const rows=[1,2].map((n,i)=>({iso:'2026-01-01',money:n*300,month:n,day:'01/0'+n+'/2026',org:'עמותה לדוגמה '+n,id:String(n),receipt:String(n),eligible:true,status:'מאושר',proof:[],digital:i?'missing':'indicator',tax:i?'':'012345',sources:[[status.accounts[i],'test','synthetic']],finding:{verified:false,version:0}}))
  const data={accounts:status.accounts,workspace:{name:'משפחה לדוגמה',owner:'דוגמה',primaryAccount:'one'},people:{one:{name:'דוגמה א',address:'one@example.invalid'},two:{name:'דוגמה ב',address:'two@example.invalid'}},revision:'demo',credit:315,creditInfo:{year:2026,basis:900,rule:[207,10354816],verified:0,pending:900},rows,files:['combined'],review:status.accounts.map(a=>[a,'review-'+a,'pdf']),potential:status.accounts.map((a,i)=>['','potential-'+a,'',i,'',false,a])}
  let cancel=true
  p.on('dialog',d=>cancel?d.dismiss():d.accept())
  await p.route('**/*',async r=>{
   const url=new URL(r.request().url()),name=url.pathname
   if(name==='/schedule'){
    const {mode,time,confirm}=r.request().postDataJSON()
    calls.push(mode)
    if(mode==='enable'&&confirm)Object.assign(status,{enabled:true,time})
    if(mode==='disable')status.enabled=false
    return r.fulfill({json:status})
   }
   if(name==='/status')return r.fulfill({json:{busy:false,log:[],run:'demo'}})
   if(name==='/view')return r.fulfill({json:data})
   if(name==='/finding'){
    const t=r.request().postDataJSON()
    assert.equal(t.year,2026)
    assert.equal(t.portal,'verified');assert(!('taxpayer' in t))
    rows[0].finding={...t,verified:true,version:1}
    Object.assign(data.creditInfo,{verified:300,pending:600})
    return r.fulfill({json:{}})
   }
   if(['/','/ui.js','/icon.svg'].includes(name))return r.fulfill({path:path.join(__dirname,'../ui',name==='/'?'ui.html':name.slice(1))})
   return r.abort()
  })
  const key='0'.repeat(64)
  step='home'
  await p.addInitScript(v=>sessionStorage.setItem('local',v),key)
  await p.goto('http://localhost:9797/')
  await p.waitForSelector('#digitalFilter')
  assert(await p.evaluate(()=>document.documentElement.dir==='rtl'&&document.documentElement.scrollWidth<=innerWidth+2))
  {
   assert.deepEqual(await p.locator('#nav button').evaluateAll(bs=>bs.map(b=>b.id.slice(2))),['guide','accounts','home','scan','review','upload','automation','report','submit'])
   assert((await p.innerText('#n-guide')).includes('הדרכת משתמשים'))
   await p.click('#n-guide')
   const guide=await p.innerText('.guide')
   const order=['מרכז בדיקה','העלאת קבלות ידנית','אוטומציה ועדכונים'].map(t=>guide.indexOf(t))
   assert(order[0]>=0&&order[0]<order[1]&&order[1]<order[2])
   await p.click('#n-upload')
   assert.match(await p.innerText('#content'),/משלימה את הסריקה/)
   await p.evaluate(()=>lock(true))
   await p.click('#n-review')
   await p.evaluate(()=>{running=true;lock(false)})
   await p.click('[data-filter="two"]')
   assert.match(await p.innerText('#reviewTable'),/two@example/)
   assert.doesNotMatch(await p.innerText('#reviewTable'),/one@example/)
   await p.click('#potTab')
   assert.match(await p.innerText('#content'),/נקלט.*שמירה/)
   assert.match(await p.innerText('#reviewTable'),/two@example/)
   assert.doesNotMatch(await p.innerText('#reviewTable'),/one@example/)
   await p.click('#n-home')
   await p.evaluate(()=>{running=false;lock(false)})
   await p.selectOption('#digitalFilter','number')
   assert.equal(await p.locator('#receipts [data-pdf]').count(),1)
   await p.selectOption('#digitalFilter','attention')
   assert.equal(await p.locator('#receipts [data-pdf]').count(),2)
   step='synthetic reporting'

   await p.locator('.finding summary').first().click()
   await p.locator('.finding .portal').first().selectOption('verified')
   await p.evaluate(()=>window.dispatchEvent(new Event('focus')))
   assert.equal(await p.locator('.finding .portal').first().inputValue(),'verified')
   cancel=false
   await p.locator('[data-finding]').first().click()
   await p.waitForFunction(()=>state.creditInfo.verified===300)
   assert.equal(await p.inputValue('#digitalFilter'),'attention')
   await p.click('#attention')
   assert.equal(await p.locator('#receipts [data-pdf]').count(),1)
  }
  step='schedule'
  await p.click('#n-automation')
  await p.waitForSelector('#enableDaily')
  {
   assert(await p.isDisabled('#enableDaily'))
   status.conflict=false;cancel=true
   await p.click('#reloadDaily')
   await p.waitForSelector('#enableDaily:enabled')
   await p.fill('#dailyTime','17:42')
   await p.click('#enableDaily');assert(!status.enabled)
   cancel=false
   await p.click('#enableDaily')
   await p.waitForSelector('#disableDaily:enabled')
   assert.equal(status.time,'17:42')

   await p.click('#disableDaily');await p.waitForSelector('#disableDaily:disabled')
   assert.deepEqual(calls,['status','status','enable','disable'])
  }
  assert.equal(errors,0)
  console.log('PASS','synthetic',width)
  await p.close()
 }
 }finally{await browser.close()}
})().catch(e=>{console.log('failed',step,e.stack.slice(0,390));process.exitCode=1})
