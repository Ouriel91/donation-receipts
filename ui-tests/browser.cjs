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
  let automatic=false
  const calls=[]
  const rows=[1,2].map((n,i)=>({iso:'2026-01-01',money:n*300,month:n,day:'01/0'+n+'/2026',org:'עמותה לדוגמה '+n,id:String(n),receipt:String(n),eligible:true,status:'מאושר',proof:[],digital:i?'missing':'indicator',tax:i?'':'012345',sources:[[status.accounts[i],'test','synthetic']],finding:{verified:false,version:0}}))
  const data={accounts:status.accounts,workspace:{name:'משפחה לדוגמה',owner:'דוגמה',primaryAccount:'one'},people:{one:{name:'דוגמה א',address:'one@example.invalid'},two:{name:'דוגמה ב',address:'two@example.invalid'}},revision:'demo',credit:315,creditInfo:{year:2026,basis:900,rule:[207,10354816],verified:0,pending:900},rows,files:['combined'],review:status.accounts.map(a=>[a,'review-'+a,'pdf']),potential:status.accounts.map((a,i)=>['','potential-'+a,'',i,'',false,a])}
  Object.assign(data,{scanned:true,locations:{reports:'C:/Demo/Reports',receipts:'C:/Demo/Receipts',exports:'C:/Demo/Exports'},
   fileDates:{combined:'19/05/2026 09:15'},registry:{count:75000,source:'official_api',updated:'2026-05-19T09:00:00Z'}})
  for(const a of data.accounts)Object.assign(data.people[a],{verified:true,connected:true,status:'מחוברת'})
  rows.forEach((r,i)=>Object.assign(r,{number:'58012345'+i,receipt:'R-2026-00000'+(i+1)}))
  data.review.forEach((r,i)=>{r[1]='invalid_donation_date';r[2]='מסמך לדוגמה '+(i+1)})
  data.potential.forEach((r,i)=>{r[0]='12/05/2026';r[1]='אישור תרומה לדוגמה';r[2]='ממתין לבדיקה'})
  let cancel=true
  p.on('dialog',d=>cancel?d.dismiss():d.accept())
  await p.route('**/*',async r=>{
   const url=new URL(r.request().url()),name=url.pathname
   if(name==='/export-history')return r.fulfill({json:[{year:2026,created:'2026-05-19T09:20',count:2,total:900}]})
   if(name==='/schedule'){
    const {mode,time,confirm}=r.request().postDataJSON()
    calls.push(mode)
    if(mode==='enable'&&confirm)Object.assign(status,{enabled:true,time})
    if(mode==='disable')status.enabled=false
    return r.fulfill({json:status})
   }
   if(name==='/status')return r.fulfill({json:automatic?{automatic:true,busy:true,log:[],run:'auto',stages:status.run.stages}:{busy:false,log:[],run:'demo'}})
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
  await p.clock.setFixedTime(new Date('2026-12-31T21:59:00Z'))
  await p.goto('http://localhost:9797/')
  await p.waitForSelector('#digitalFilter')
  step='year rollover and receipt edits'
  assert.equal(await p.inputValue('#year'),'2026')
  await p.clock.setFixedTime(new Date('2026-12-31T22:01:00Z'))
  await p.evaluate(()=>refresh())
  assert.equal(await p.inputValue('#year'),'2026')
  assert.equal(await p.locator('#year option').first().getAttribute('value'),'2027')
  const originalNumber=rows[0].receipt
  rows[0].receipt=''
  await p.route('**/quality',r=>r.fulfill({json:[{account:'one',counts:{actionable:1},
   rows:[{publication:'test',actionable:true,issues:['missing_name','missing_source']}]}]}))
  await p.route('**/number-preview',r=>r.fulfill({json:{edit_token:'synthetic',suggestion:'0017'}}))
  await p.route('**/number-save',r=>{
   const request=r.request().postDataJSON()
   assert.equal(request.token,'synthetic')
   rows[0].receipt=request.value
   return r.fulfill({json:{}})
  })
  await p.evaluate(()=>refresh())
  for(const filter of ['action','org','pdf','missing']){
   await p.selectOption('#issue',filter)
   await p.waitForFunction(()=>document.querySelectorAll('[data-number]').length===1)
   assert.equal(await p.locator('[data-number]').first().getAttribute('data-number'),'1')
  }
  await p.click('[data-number]')
  assert.equal(await p.inputValue('#numberValue'),'0017')
  await p.click('#numberCancel')
  assert.equal(rows[0].receipt,'')
  await p.click('[data-number]')
  await p.fill('#numberValue','0009')
  cancel=false
  await p.click('#numberSave')
  await p.waitForFunction(()=>document.querySelectorAll('[data-number]').length===0)
  assert.equal(rows[0].receipt,'0009')
  cancel=true
  rows[0].receipt=originalNumber
  await p.selectOption('#issue','')
  await p.evaluate(()=>refresh())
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
  step='daily recovery'
  status.run.stages=[{name:'account_1_primary',account:'one',status:'success_with_pending',messages_checked:17,new_messages:4,published:2,pending_review:1},
   {name:'combined_2026',status:'success',reports_checked:1,reports_updated:0,unchanged_reports:1}]
  status.missed=true
  await p.click('#reloadDaily')
  await p.waitForSelector('#dailyDelta :text("הוחמצה")')
  assert((await p.innerText('#dailyDelta')).includes('דוחות ללא שינוי 1'))
  await p.click('[data-fix="one"]')
  assert.equal(await p.evaluate(()=>document.activeElement.id),'auth-one')
  automatic=true
  status.running=true
  status.run.status='running'
  status.run.stages.push({name:'account_2_primary',account:'two',status:'running'})
  await p.reload()
  await p.waitForSelector('#scanStage:text("עדכון אוטומטי")')
  assert(await p.isDisabled('#combine'))
  await p.click('#n-report')
  assert((await p.innerText('#activitySummary')).includes('הודעות שנבדקו 17'))
  automatic=status.running=status.missed=false
  await p.waitForSelector('#scanProgress',{state:'hidden'})
  await p.click('#n-home')
  step='all tabs'
  Object.assign(status,{enabled:true,time:'09:00',app:'C:/Demo/App',workspace:'C:/Demo/Data',last:'19/05/2026 09:00',next:'20/05/2026 09:00',
   run:{status:'success_with_pending',problems:{},seconds:43,stages:status.run.stages.slice(0,2)}})
  async function inspectTab(tab,image){
   step='screen '+image
   await p.click('#n-'+tab)
   if(tab==='automation')await p.waitForSelector('#enableDaily')
   if(tab==='report')await p.waitForSelector('#historyOpen0')
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2))
   assert.equal(await p.getAttribute('#n-'+tab,'aria-current'),'page')
   assert(await p.evaluate(()=>[...document.querySelectorAll('.identifier')].every(el=>getComputedStyle(el).whiteSpace==='nowrap')))
   if(image&&width===1440&&process.env.DR_CAPTURE==='1')
    await p.screenshot({path:path.join(__dirname,'../ui/help',image+'.png'),animations:'disabled'})
  }
  for(const [tab,img] of Object.entries({guide:'',accounts:'accounts',home:'dashboard',scan:'scan',review:'review',upload:'upload',automation:'automation',report:'history',submit:'submit'})){
   await inspectTab(tab,img)
   if(tab==='scan'){
    await p.click('#delta')
    await inspectTab('scan','delta')
   }
  }
  data.people.one.connected=data.people.two.connected=false
  await p.click('#refresh')
  await p.click('#n-scan')
  await p.click('#connect')
  await p.waitForSelector('#n-accounts.active')
  data.people.one.connected=data.people.two.connected=true
  await p.click('#n-home')
  step='historical review'
  Object.assign(rows[0],{eligibility:'unknown',number:'580123456',eligible:false})
  Object.assign(rows[1],{eligibility:'invalid',number:'',eligible:false})
  data.publicationPending=true
  await p.route('**/publish-review',r=>{
   data.publicationPending=false
   return r.fulfill({json:{years:[2026]}})
  })
  await p.route('**/proposal',r=>r.fulfill({json:r.request().postDataJSON().selected?
   {value:'580123456',issuer:'דוגמה',name:'מוסד דוגמה',before:'5801234560',fingerprint:'demo'}:{search:true}}))
  await p.route('**/search',r=>r.fulfill({json:[['580123456','מוסד דוגמה']]}))
  await p.route('**/check-date',r=>r.fulfill({json:{detail:'לא ידוע לתאריך התרומה'}}))
  await p.click('#refresh')
  await p.click('#n-review')
  await p.click('#resumeReview')
  await p.waitForSelector('#resumeReview',{state:'detached'})
  await p.click('[data-filter=""]')
  await p.click('[data-sha]')
  await p.fill('#issuerQuery','580123456')
  await p.click('#issuerFind')
  await p.click('[data-candidate]')
  await p.waitForSelector('#confirmIssuer')
  assert((await p.innerText('#issuerChoice')).includes('5801234560'))
  await p.click('#closeIssuer')
  await p.click('[data-history]')
  await p.waitForSelector('#taxFile')
  assert((await p.innerText('#historyTitle')).includes('580123456'))
  step='guided proof'
  const original=Buffer.from('synthetic official document')
  let preview
  await p.route('**/evidence',r=>{
   const body=r.request().postDataJSON()
   preview=JSON.parse(body.proofText)
   assert.equal(body.document,original.toString('base64'))
   return r.fulfill({json:{name:'דוגמה',proof:preview,count:1,conflict:false}})
  })
  await p.setInputFiles('#proofDocument',{name:'demo.pdf',mimeType:'application/pdf',buffer:original})
  await p.fill('#proofUrl','https://www.gov.il/example')
  await p.fill('#proofTime',await p.evaluate(()=>new Date(Date.now()-86400000-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16)))
  await p.fill('#proofNumber','580123456')
  await p.fill('#taxFile','900000001')
  await p.selectOption('#intervals select','approval_periods')
  await p.locator('#intervals input').first().fill('2026-01-01')
  await p.locator('#intervals input').last().fill('2026-12-31')
  cancel=true
  await Promise.all([p.waitForEvent('dialog'),p.click('#proofPreview')])
  assert.equal(preview.evidence_sha256,require('crypto').createHash('sha256').update(original).digest('hex'))
  assert.deepEqual(preview.approval_periods,[['2026-01-01','2026-12-31']])
  await p.click('#checkDate')
  await p.waitForSelector('#message:text("לא ידוע לתאריך התרומה")')
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2))
  step='first launch'
  const installation={version:'test',app:'C:/Example',port:8766,data:null}
  Object.assign(data,{installation,setup:true,suggested:'C:/ExampleData'})
  await p.route('**/configure',r=>{
   installation.data=r.request().postDataJSON().path
   Object.assign(data,{setup:false,accounts:[],files:[],review:[],potential:[],registry:{count:0}})
   return r.fulfill({json:{}})
  })
  await p.reload()
  await p.click('#chooseLocation')
  await p.click('#installation summary')
  assert((await p.innerText('#installation')).includes(data.suggested))
  await p.click('#openRegistry')
  assert(await p.evaluate(()=>document.activeElement.id==='registry'))
  await p.click('#toGmail')
  assert((await p.innerText('#add')).includes('Personal Mode'))
  await p.setInputFiles('#json',{name:'demo.json',mimeType:'application/json',
    buffer:Buffer.from(JSON.stringify({installed:{project_id:'demo-project'}}))})
  await p.waitForSelector('#projectLink a[href$="project=demo-project"]')
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2))
  await p.click('#skipGmail')
  await p.waitForSelector('#n-home.active')
  step='manual registry'
  await p.click('#n-accounts')
  await p.route('**/registry-csv',r=>{
   assert.equal(r.request().headers()['content-type'],'application/octet-stream')
   assert.equal(r.request().postDataBuffer().toString(),'test-csv')
   data.registry={count:75234,source:'manual_csv',updated:'2026-01-01T00:00:00Z'}
   return r.fulfill({json:{}})
  })
  await p.click('summary:text("ייבוא ידני")')
  await p.setInputFiles('#registryFile',{name:'demo.csv',mimeType:'text/csv',buffer:Buffer.from('test-csv')})
  await p.click('#registryImport')
  await p.waitForSelector('p:text("CSV בייבוא ידני")')
  assert((await p.innerText('#content')).includes('75,234'))
  step='verification recovery'
  data.accounts=['one']
  data.people.one.project='demo-project'
  await p.click('#refresh')
  await p.click('#n-accounts')
  let checking=false
  await p.route('**/verify',r=>{checking=true;return r.fulfill({json:{}})})
  await p.route('**/status',r=>r.fulfill({json:{run:'verify',busy:checking,log:['test'],
    verifying:'one',phase:'2/4',result:checking?'':'Gmail API'}}))
  await p.click('#auth-one')
  await p.waitForSelector('#scanStage:text("2/4")')
  checking=false
  await p.waitForSelector('#message a[href$="project=demo-project"]')
  step='damaged registry'
  data.registryFailure='unavailable'
  await p.click('#refresh')
  await p.waitForSelector('#retryRegistry')
  delete data.registryFailure
  data.files=['combined']
  await p.click('#retryRegistry')
  await p.waitForSelector('#n-home.active')
  assert.equal(errors,0)
  console.log('PASS','synthetic',width)
  await p.close()
 }
 }finally{await browser.close()}
})().catch(e=>{console.log('failed',step,e.stack.slice(0,390));process.exitCode=1})
