const path=require('path'),assert=require('assert')
const {chromium}=require('playwright-core')
let step='launch'
;(async()=>{
 const browser=await chromium.launch(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{channel:'chrome',headless:true})
 try {
 if(process.argv.includes('--correction'))return await correction(browser)
 if(process.argv.includes('--quality'))return await quality(browser,process.argv.at(-1))
 for(const width of [1440,390]){
  const p=await browser.newPage({locale:'he-IL',viewport:{width,height:910}})
  p.setDefaultTimeout(18000)
  let errors=0
  p.on('pageerror',e=>{errors++;console.log(e.stack.slice(0,270))})
  const status={accounts:['one','two'],enabled:false,time:'09:00',conflict:true,run:{status:'partial',problems:{one:'mailbox_mismatch'}}}
  let automatic=false
  const calls=[]
  const rows=[1,2].map((n,i)=>({iso:'2026-01-01',money:n*300,month:n,day:'01/0'+n+'/2026',org:'עמותה לדוגמה '+n,id:String(n),receipt:String(n),eligible:true,status:'מאושר',proof:[],digital:i?'missing':'indicator',tax:i?'':'012345',sources:[[status.accounts[i],'test','synthetic']],finding:{verified:false,version:0}}))
  const data={accounts:status.accounts,workspace:{name:'משפחה לדוגמה',owner:'דוגמה',primaryAccount:'one'},people:{one:{name:'דוגמה א',address:'one@example.invalid'},two:{name:'דוגמה ב',address:'two@example.invalid'}},revision:'demo',publicationTrusted:true,credit:315,creditInfo:{year:2026,basis:900,rule:[207,10354816],verified:0,pending:900},rows,files:['combined'],review:status.accounts.map(a=>[a,'review-'+a,'pdf']),potential:status.accounts.map((a,i)=>['','potential-'+a,'',i,'',false,a])}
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
   if(name==='/quality')return r.fulfill({json:[]})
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
  assert.equal(await p.locator('[data-number]').count(),0)
  rows[0].receipt=''
  data.publicationTrusted=true
  const finishQuality=()=>p.evaluate(async()=>{while(qualityWork)await qualityWork})
  const refreshAndInspect=async(focus=false)=>{
   await p.evaluate(focus=>refresh(focus),focus)
   await finishQuality()
  }
  await finishQuality()
  let protectedRow=true,approved=false,qualityCalls=0
  await p.route('**/quality',r=>{
   qualityCalls++
   return r.fulfill({json:[]})
  })
  await refreshAndInspect()
  await refreshAndInspect(true)
  assert.equal(qualityCalls,1)
  data.revision='next'
  await refreshAndInspect(true)
  assert.equal(qualityCalls,2)
  await p.evaluate(()=>{state.qualityAt-=31000;return refresh(true)})
  await finishQuality()
  assert.equal(qualityCalls,3)
  await p.route('**/quality',r=>r.fulfill({status:400,json:{error:'quality unavailable'}}),{times:1})
  await refreshAndInspect()
  assert.match(await p.innerText('#qualityWarning'),/quality unavailable/)
  await refreshAndInspect(true)
  assert.match(await p.innerText('#qualityWarning'),/quality unavailable/)
  assert.equal(qualityCalls,3)
  await refreshAndInspect()
  assert.equal(qualityCalls,4)
  assert(await p.locator('#qualityWarning').isHidden())
  data.revision='demo'
  const pdfs=[]
  let releaseInspection
  const inspection=new Promise(resolve=>{releaseInspection=resolve})
  await p.route('**/quality',async r=>{
   await inspection
   return r.fulfill({json:[{account:'one',counts:{actionable:1},
    rows:[{publication:'test',actionable:true,issues:['missing_name','missing_source'],
     duplicate:!protectedRow&&!approved,edit_token:protectedRow?null:'synthetic',
     explanation:protectedRow?'המספר מוגן בעקבות החלטה קודמת.':''}]}]})
  })
  await p.evaluate(()=>refresh())
  const finding=p.locator('.finding summary').first()
  await finding.click()
  releaseInspection()
  await finishQuality()
  assert.equal(await p.locator('.finding details[open]').count(),1)
  assert.doesNotMatch(await p.innerText('#receipts'),/החלטה קודמת/)
  await finding.click()
  await p.waitForFunction(()=>document.querySelector('#receipts').innerText.includes('החלטה קודמת'))
  assert.equal(await p.locator('[data-number]').count(),0)
  protectedRow=false
  await p.route('**/duplicate-preview',r=>{
   assert.equal(r.request().postDataJSON().focus,'test')
   return r.fulfill({json:{removed:1,approval:'preview',archive_to_survivor:[[['March',8],['March',7]]],
    amounts:[300],comparisons:[{rows:[7,8].map(n=>['March',n,'0009','15/03/2025',300]),hashes:['a','b']}]}})
  })
  await p.route('**/pdf',r=>{pdfs.push(r.request().postDataJSON().sha);return r.fulfill({body:'%PDF-synthetic'})})
  await p.route('**/duplicate-approve',r=>{
   assert.equal(r.request().postDataJSON().approval,'preview')
   approved=true
   return r.fulfill({json:{removed:1,snapshot:'synthetic'}})
  })
  await p.route('**/number-preview',r=>r.fulfill({json:{edit_token:'synthetic',suggestion:'0017'}}))
  await p.route('**/number-save',r=>{
   const request=r.request().postDataJSON()
   assert.equal(request.token,'synthetic')
   rows[0].receipt=request.value
   return r.fulfill({json:{}})
  })
  await refreshAndInspect()
  for(const filter of ['action','org','pdf','missing']){
   await p.selectOption('#issue',filter)
   await p.waitForFunction(()=>document.querySelectorAll('[data-number]').length===1)
   assert.equal(await p.locator('[data-number]').first().getAttribute('data-number'),'1')
  }
  await p.click('[data-number]')
  assert.equal(await p.inputValue('#numberValue'),'0017')
  await p.click('#numberCancel')
  assert.equal(rows[0].receipt,'')
  await p.route('**/number-preview',r=>r.fulfill({json:{token:'verified',edit_token:'synthetic',suggestion:'0017'}}),{times:1})
  await p.route('**/duplicate-preview',r=>r.fulfill({status:400,json:{error:'pair unavailable'}}),{times:1})
  await p.click('[data-number]')
  assert.match(await p.innerText('dialog'),/pair unavailable/)
  await p.fill('#numberValue','0009')
  cancel=false
  await p.click('#numberSave')
  await p.waitForFunction(()=>document.querySelectorAll('[data-number]').length===0)
  await p.waitForSelector('dialog [data-source]')
  assert.match(await p.innerText('dialog'),/יישאר בדוח/)
  await p.click('dialog button[value=""]')
  assert(!approved)
  assert.equal(rows[0].receipt,'0009')
  await p.selectOption('#issue','duplicate')
  await p.route('**/duplicate-preview',r=>r.fulfill({json:{removed:1}}),{times:1})
  await p.click('[data-duplicate-review]')
  await p.waitForFunction(()=>document.querySelector('#message').textContent.includes('לא בוצע איחוד'))
  assert(!approved)
  await p.click('[data-duplicate-review]')
  assert(await p.isDisabled('button[value="archive"]'))
  for(const i of [0,1])await p.click('[data-source="'+i+'"]')
  await p.click('button[value="archive"]')
  await p.waitForFunction(()=>document.querySelector('#issue option[value="duplicate"]').text.endsWith('(0)'))
  assert(approved)
  assert.deepEqual(pdfs,['a','b'])
  assert.equal(await p.locator('[data-duplicate-review]').count(),0)
  await p.unroute('**/quality')
  await p.route('**/quality',r=>r.fulfill({json:[]}))
  cancel=true
  rows[0].receipt=originalNumber
  await p.selectOption('#issue','')
  await refreshAndInspect()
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
})().catch(e=>{console.error('failed',step,e.stack);process.exitCode=1})


// Playwright drives the actual Python dispatcher through a synthetic pytest fixture.
async function correction(browser){
 const replies=require('node:readline').createInterface({input:process.stdin})[Symbol.asyncIterator]()
 try{
  const p=await browser.newPage()
  p.setDefaultTimeout(60000)
  p.on('dialog',d=>d.accept())
  const errors=[]
  p.on('pageerror',err=>errors.push(err.message))
  await p.clock.setFixedTime(new Date('2025-04-01T12:00:00Z'))
  await p.route('**/*',async route=>{
   const action=new URL(route.request().url()).pathname.slice(1)
   if(['','ui.js','icon.svg'].includes(action))
    return route.fulfill({path:path.join(__dirname,'../ui',action||'ui.html')})
   if(action==='status')return route.fulfill({json:{busy:false,log:[],run:'test'}})
   if(action==='pdf')return route.fulfill({body:'%PDF-synthetic'})
   console.log(JSON.stringify([action,route.request().postDataJSON()]))
   const reply=await replies.next()
   await route.fulfill({json:JSON.parse(reply.value)})
  })
  await p.goto('http://receipt.test/#'+'0'.repeat(64))
  await p.click('[data-number] >> nth=0')
  await p.click('#numberPair')
  async function readBoth(){
   await p.click('[data-source="0"]')
   await p.click('[data-source="1"]')
  }
  await readBoth()
  await p.click('button[value="fill"]')
  await p.waitForSelector('button[value="archive"]')
  await p.click('dialog button[value=""]')
  assert.equal(await p.locator('[data-number]').count(),0)
  assert.equal(await p.locator('[data-duplicate-review]').count(),2)
  for(const n of [2,3]){
   await p.selectOption('#issue','manualNumber')
   await p.locator('tr').filter({hasText:'1000'+n}).locator('[data-number]').click()
   await p.fill('#numberValue','A-10'+n)
   await p.click('#numberSave')
   await p.waitForFunction(value=>!busy&&state.rows.some(r=>r.receipt===value),'A-10'+n)
  }
  await p.reload()
  await p.click('[data-duplicate-review] >> nth=0')
  await readBoth()
  await p.click('button[value="archive"]')
  await p.waitForFunction(()=>!busy&&!qualityWork&&state.rows.length===6)
  assert.equal(await p.locator('[data-duplicate-review]').count(),0)
  for(const action of ['delta','full']){
   await p.evaluate(async action=>{
    await api(action)
    await refresh()
    while(qualityWork)await qualityWork
   },action)
   assert.deepEqual(await p.evaluate(()=>state.rows.map(r=>r.receipt).sort()),
    ['0017','10004','10005','10006','A-102','A-103'])
  }
  assert.deepEqual(errors,[])
 }finally{process.stdin.destroy()}
}


async function quality(browser, origin){
 const context=await browser.newContext()
 const main=await context.newPage(), other=await context.newPage()
 const errors=[]
 for(const page of [main,other]){
  page.setDefaultTimeout(25000)
  page.on('pageerror',err=>errors.push(err.message))
  await page.clock.setFixedTime(new Date('2025-04-01T12:00:00Z'))
 }
 const control=(options={})=>context.request.post(origin+'/test-control',{
  headers:{Origin:origin,'X-Local':'0'.repeat(64)},data:{year:2025,...options}
 }).then(r=>r.json())
 const until=async test=>{
  for(let n=0;n<400;n++){
   if(await test())return
   await new Promise(resolve=>setTimeout(resolve,50))
  }
  assert.fail('Timed out waiting for dispatcher or browser')
 }
 const launch=page=>page.goto(origin+'/#'+'0'.repeat(64))
 const ready=page=>page.waitForSelector('[data-number]')
 let busyReplies=0
 other.on('response',r=>{if(r.url().endsWith('/quality')&&!r.ok())busyReplies++})
 await control({pause:true})
 await launch(main)
 await until(async()=>{const r=await control();return r.gate&&r.calls.length===1})
 await launch(other)
 await until(()=>busyReplies===1)
 const baseline=process.env.RECEIPT_QUALITY_BASELINE
 if(baseline){
  await other.waitForFunction(()=>document.querySelector('#message').textContent.includes('מתבצעת פעולה אחרת'))
  await control({resume:true})
  await ready(main)
  assert.equal(await other.locator('[data-number]').count(),0)
  assert((await other.innerText('#message')).includes('בדיקת האיכות לא הושלמה'))
  console.log('BASELINE REPRODUCED: second tab received dispatcher busy, warning persisted, corrections unavailable')
  return
 }
 // A competing tab starts with a busy response and recovers without a click.
 await control({resume:true})
 await Promise.all([ready(main),ready(other)])
 assert.deepEqual((await control()).calls,[2025])
 assert.equal(await other.innerText('#message'),'Unrelated report warning')
 console.log('PASS actual dispatcher contention and automatic recovery')

 await other.reload()
 await ready(other)
 const cdp=await context.newCDPSession(other)
 await Promise.all([other.waitForEvent('load'),cdp.send('Page.reload',{ignoreCache:true})])
 await ready(other)
 const popup=other.waitForEvent('popup')
 await other.click('[data-pdf]')
 await (await popup).close()
 await other.bringToFront()
 await other.evaluate(async()=>{window.dispatchEvent(new Event('focus'));if(viewLoad)await viewLoad.promise})
 await ready(other)
 assert.deepEqual((await control()).calls,[2025])
 console.log('PASS reload, hard reload, PDF and focus reuse')

 // Keep the dispatcher busy while the user selects another year and navigates back.
 await control({pause:true})
 await main.click('#refresh')
 await until(async()=>{const r=await control();return r.gate&&r.calls.length===2})
 await main.click('#refresh')
 await until(()=>main.evaluate(()=>!viewLoad))
 assert.deepEqual((await control()).calls,[2025,2025])
 await main.selectOption('#year','2024')
 await main.click('#n-report')
 await main.click('#n-home')
 await control({resume:true})
 await main.waitForFunction(()=>state?.rows[0]?.issues?.[0]?.edit_token==='2024.1')
 assert.equal(await main.inputValue('#year'),'2024')
 assert.deepEqual((await control()).calls,[2025,2025,2024])
 console.log('PASS year and navigation changes during an active inspection')

 // Delay delivery until another publication exists, after the dispatcher released its gate.
 let release
 const hold=new Promise(resolve=>{release=resolve})
 let held=false
 await main.route('**/quality',async route=>{
  const reply=await route.fetch()
  held=true
  await hold
  await route.fulfill({response:reply})
 },{times:1})
 await main.click('#refresh')
 await until(()=>held)
 await control({publish:true})
 release()
 await main.waitForFunction(()=>state?.rows[0]?.issues?.[0]?.edit_token==='2024.2')
 assert.equal(await main.evaluate(()=>state.revision),'2024.2')
 // A revision change before admission to the gate must recover as well.
 held=false
 const admission=new Promise(resolve=>{release=resolve})
 await main.route('**/quality',async route=>{
  held=true
  await admission
  await route.continue()
 },{times:1})
 await main.click('#refresh')
 await until(()=>held)
 await control({publish:true})
 release()
 await main.waitForFunction(()=>state?.rows[0]?.issues?.[0]?.edit_token==='2024.3')
 assert(await main.locator('#qualityWarning').isHidden())
 console.log('PASS delayed and rejected inspection results after publication revision')

 // A refresh after publication must supersede a passive view request started before it.
 held=false
 const oldView=new Promise(resolve=>{release=resolve})
 await main.route('**/view',async route=>{
  const reply=await route.fetch()
  held=true
  await oldView
  await route.fulfill({response:reply})
 },{times:1})
 const oldRefresh=main.evaluate(()=>refresh(true))
 await until(()=>held)
 await control({publish:true})
 await main.evaluate(()=>refresh())
 release()
 await oldRefresh
 await main.waitForFunction(()=>state?.rows[0]?.issues?.[0]?.edit_token==='2024.4')
 console.log('PASS a fresh load supersedes a delayed passive view')

 await control({failure:true})
 const beforeFailure=(await control()).calls.length
 await main.click('#refresh')
 await main.waitForFunction(()=>document.querySelector('#qualityWarning').textContent.includes('Synthetic inspection failure'))
 assert.equal((await control()).calls.length,beforeFailure+1)
 assert.equal(await main.innerText('#message'),'Unrelated report warning')
 await control({failure:false})
 await main.evaluate(()=>message('Unrelated correction message',true))
 await main.click('#refresh')
 await ready(main)
 assert(await main.locator('#qualityWarning').isHidden())
 assert.equal(await main.innerText('#message'),'Unrelated correction message')
 console.log('PASS genuine error remains visible, success clears only quality warning')

 const beforeBusy=(await control()).calls.length
 await control({pause:true})
 await main.click('#refresh')
 await until(async()=>{const r=await control();return r.gate&&r.calls.length===beforeBusy+1})
 let saves=0
 other.on('request',r=>{if(r.url().endsWith('/number-save'))saves++})
 const saveError=await other.evaluate(()=>api('number-save').catch(error=>error.message))
 assert.match(saveError,/מתבצעת פעולה אחרת/)
 const failedAttempts=busyReplies
 await other.click('#refresh')
 await other.waitForFunction(()=>document.querySelector('#qualityWarning').textContent.includes('מתבצעת פעולה אחרת'))
 assert.equal(busyReplies-failedAttempts,7)
 assert.equal(saves,1)
 assert.equal((await control()).calls.length,beforeBusy+1)
 await control({resume:true})
 await ready(main)
 console.log('PASS bounded busy retries and a single mutation attempt')
 assert.deepEqual(errors,[])
}
