const $=id=>document.getElementById(id)
const launch=location.hash.slice(1)
if(launch)history.replaceState(null,'','/')
if(/^[0-9a-f]{64}$/.test(launch))sessionStorage.setItem('local',launch)
const key=sessionStorage.getItem('local')
const paths={
 owner:'M12 3a4 4 0 1 0 0 8 4 4 0 1 0 0-8M4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2',
 home:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 scan:'M3 9V4h5M16 4h5v5M21 15v5h-5M8 20H3v-5M2 12h20',
 upload:'M12 16V3m-5 5 5-5 5 5M3 15v6h18v-6',
 review:'M10 3a7 7 0 1 0 .1 0M15 15l6 6M10 7v4M10 14h.1',
 report:'M5 3h10l4 4v14H5zM14 3v6h5M9 17v-2m3 2v-6m3 6v-4',
 accounts:'M2 5h20v14H2z M2 5l10 8L22 5',
 down:'M12 3v12m-5-5 5 5 5-5M3 16v5h18v-5',
 doc:'M5 3l3 2 4-2 4 2 3-2v18l-3-2-4 2-4-2-3 2zM9 9h6m-6 5h4',
 money:'M3 5h18v14H3zM12 9a3 3 0 1 0 .1 0M6 12h.1M18 12h.1',
 check:'M12 2l9 4v6q-1 7-9 10Q4 19 3 12V6zM8 12l3 3 5-6',
 arrow:'M15 6l-6 6 6 6'}
const icon=n=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[n]+'"/></svg>'
const labels={
 guide:'הדרכת משתמשים',accounts:'חשבונות Gmail',home:'סקירה שנתית',
 scan:'סריקת Gmail',review:'מרכז בדיקה',
 upload:'העלאת קבלות ידנית',automation:'אוטומציה ועדכונים',report:'דוחות וייצוא',submit:'הכנת תיק להגשה'
}
paths.guide=paths.review;paths.submit=paths.report
const desc={home:'תמונת מצב לפי הדוח המאוחד האחרון',scan:'תצוגה מקדימה לפני פנייה לגוגל',upload:'קליטת קובצי PDF מהמחשב',review:'קבלות שדורשות תשומת לב והודעות שעשויות להכיל קבלה',report:'הורדת דוחות Excel מהמחשב הזה',accounts:'לכל תיבת דואר נדרש לקוח Google נפרד'}
Object.assign(desc,{guide:'מדריך קצר לשימוש במחשב האישי',submit:'עותק חדש ונפרד בכל הכנה'})
paths.automation=paths.scan;desc.automation='תזמון עדכון מצטבר ובדיקת ההפעלה האחרונה'
let state,page='home',mode='full',selected='',busy=false,timer,token,tab='review'
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const price=n=>n===null?'—':new Intl.NumberFormat('he-IL',{style:'currency',currency:'ILS',minimumFractionDigits:0,maximumFractionDigits:2}).format(n)
const btn=(id,text,i,primary=false)=>'<button id="'+id+'" class="'+(primary?'primary':'')+'">'+(i?icon(i):'')+text+'</button>'
const field=(label,control)=>'<label>'+label+control+'</label>'
const card=body=>'<section class="card stack">'+body+'</section>'
function message(text='',error=false){$('message').hidden=!text;$('message').textContent=text;$('message').className=error?'error':''}
let qualityRequest, foregroundRequests=0
async function api(action,data={}){
 const csv=action==='registry-csv'
 const body=csv?data:JSON.stringify({year:+$('year').value,...data})
 // Wait for this tab's active inspection before taking the gate for an explicit action.
 const foreground=!['quality','status','view','excel','pdf','export-history','schedule'].includes(action)
  ||action==='schedule'&&data.mode&&data.mode!=='status'
 if(foreground)foregroundRequests++
 try{
  if(foreground&&qualityRequest)await qualityRequest.catch(()=>{})
  const res=await fetch('/'+action,{method:'POST',headers:{'Content-Type':csv?'application/octet-stream':'application/json','X-Local':key},body})
  if(res.status===403){
   sessionStorage.removeItem('local')
   throw Error('החיבור הסתיים. פתחו את היישום שוב דרך start.cmd')
  }
  if(!res.ok){
   const result=await res.json()
   const error=Error(result.error||'יש לרענן את הדף')
   if(action==='quality'&&res.status===409&&result.code==='dispatcher_busy')error.dispatcherBusy=true
   throw error
  }
  return await (['excel','pdf'].includes(action)?res.blob():res.json())
 }finally{
  if(foreground)foregroundRequests--
 }
}
function guard(fn){return async e=>{try{await fn(e)}catch(err){message(err.message,true);window.scrollTo(0,0)}}}
function click(id,fn){if($(id))$(id).onclick=guard(fn)}
const identifierText=value=>'<bdi dir="ltr" class="identifier">'+esc(value??'')+'</bdi>'
function accountText(a){
 const person=state.people[a]
 if(!person?.address)return esc(accountLabel(a))
 return (person.name&&person.name!==person.address?esc(person.name)+' · ':'')+identifierText(person.address)
}
function table(head,rows,empty){
 return rows.length?'<div class="tableFrame" role="region" tabindex="0" aria-label="'+esc(head.join(' · '))+'"><table><thead><tr>'+head.map(x=>'<th scope="col">'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map((x,i)=>'<td data-label="'+esc(head[i])+'">'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>':'<div class="empty">'+empty+'</div>'
}
async function download(report){
 const url=URL.createObjectURL(await api('excel',{report})), a=document.createElement('a')
 a.href=url;a.download='donations-'+$('year').value+'-'+report.replace('.','')+'.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)
}
function go(to){window.scrollTo(0,0);if(page==='submit')lastPackage=null;source='';page=to;if(to==='scan')selected='*';message(state.warning||'',!!state.warning);render()
 $('title').focus({preventScroll:true})
 $('n-'+page)?.scrollIntoView({block:'nearest',inline:'nearest'})
 loadQuality()
}
let source='', lastPackage
const pendingCount=()=>state.potential.filter(r=>!r[5]).length
const accountLabel=a=>{
 const p=state.people[a]
 return p?[...new Set([p.name,p.address])].join(' • '):({manual:'העלאה ידנית',combined:'כל הבית','.potential':'הודעות לטיפול'})[a]||'מקור לא מזוהה'
}
const display=a=>accountText(a)+(a&&a===state.workspace.primaryAccount?' • ראשית':'')
const options=()=>[...state.accounts,'manual'].map(a=>'<option value="'+esc(a)+'" '+(a===source?'selected':'')+'>'+esc(accountLabel(a))+'</option>').join('')
function gettingStarted(){
 const shot=(file,label)=>'<details class="sample"><summary>דוגמה • '+label+'</summary><a href="/help/'+file+'.png" target="_blank" rel="noopener"><img loading="lazy" alt="'+label+' עם נתוני הדגמה" src="/help/'+file+'.png"></a></details>'
 if(state.setup)return card('<h2>1 מתוך 2 • יצירת מרחב ביתי</h2><p>מרחב ביתי מרכז את הקבלות של בני הבית בדוח משותף. אפשר להתחיל גם עם קבלות ידניות בלבד.</p><h3>תיקיית הנתונים במחשב</h3><p>כאן יישמרו הגדרות החיבור הפרטיות, קבלות, דוחות, תיקים להגשה ומצב הסריקות של בני הבית. התיקייה המוצעת נפרדת מקובצי התוכנה.</p>'+
 field('תיקייה חדשה במחשב','<input id="location" dir="ltr" value="'+esc(state.suggested)+'">')+
 '<small>אפשר להשאיר את ההצעה או להקליד שם חדש בתוך תיקייה פרטית קיימת בפרופיל Windows. הימנעו מתיקיות משותפות או מסונכרנות. הבחירה נשמרת להתקנה זו.</small>'+
 '<div class="actions">'+btn('chooseLocation','יצירת תיקייה והמשך','check',true)+btn('useDefault','חזרה להצעה')+'</div><small>מאגר העמותות עדיין לא נטען. לאחר יצירת המרחב אפשר לעדכן אותו במסך חשבונות Gmail גם בלי לחבר תיבה. לכל בעל תיבה יוצרים פרויקט אישי ב־Google Cloud ומורידים ממנו קובץ JSON עם הגדרות החיבור.</small>')
 return card(`<h2>מההתקנה ועד לתיק ההגשה</h2>
 <ol class="guide">
 <li><b>מתקינים פעם אחת</b><p>לחצו לחיצה ימנית על קובץ ה־ZIP, בחרו ״חלץ הכול״ ופתחו את התיקייה שחילצתם. התקינו <a target="_blank" rel="noopener" href="https://www.python.org/downloads/windows/">Python 3.14 ל־Windows</a> עם מפעיל py. הגרסה שנבדקה היא 3.14.5. הפעילו את <bdi>install.cmd</bdi> והמתינו לסיום. בכל פתיחה הפעילו את <bdi>start.cmd</bdi> והשאירו את החלון פתוח. בפעם הראשונה אשרו את תיקיית הנתונים. בפרטי ההתקנה בראש המסך בדקו את הגרסה והנתיבים. להתקנה מקבילה בחרו תיקייה נפרדת וכתבו פורט פנוי אחר, למשל 8766, בקובץ port.txt ליד start.cmd.</p></li>
 <li><b>מכינים חיבור אישי ב־Google</b><p>בדקו לפי תמונת הפרופיל שנבחר החשבון שאת הדואר שלו רוצים לסרוק. <strong>לכל חשבון Google נדרשת הגדרה נפרדת.</strong> גם לבן או לבת הזוג חוזרים על שלבי ההגדרה והאימות מתוך החשבון שלהם.</p>
 <p>פתחו את <a href="https://console.cloud.google.com/auth/overview/personal" target="_blank" rel="noopener">ההגדרה האישית ב־Google</a>. צרו פרויקט במצב Personal Mode, בחרו <bdi>Desktop app</bdi>, אשרו את התנאים ולחצו על Continue. בחלון פרטי החיבור שנפתח לחצו על <bdi>Download JSON</bdi> ושמרו את הקובץ.</p>
 <p>פתחו את <a target="_blank" rel="noopener" href="https://console.cloud.google.com/apis/library/gmail.googleapis.com">Gmail API</a>, ודאו למעלה שנבחר <strong>אותו פרויקט</strong> ולחצו על Enable. השימוש ב־<a href="https://developers.google.com/workspace/guides/quota-usage-tiers" target="_blank" rel="noopener">Standard Tier</a> חינם בגבולות המכסה, ללא חשבון חיוב בתשלום וללא כרטיס אשראי.</p></li>
 <li><b>נותנים שם למרחב הביתי</b><p>ב״חשבונות Gmail״ אפשר לשמור את שם המרחב ואת שם בעליו במחשב. אחרי אימות מול Google אפשר לבחור במפורש תיבה ראשית של בעל המרחב. הבחירה לתצוגה בלבד ואינה מקנה גישה לתיבות נוספות. דוח הבית מאחד את הקבלות הידניות ואת כל התיבות. אפשר לסנן לפי מקור. חיבור כל תיבה נוספת דורש אישור מבעליה.</p></li>
 <li><b>מחברים את התיבה</b><p>ב״חשבונות Gmail״ הזינו את הכתובת הראשית, בחרו את קובץ ה־JSON ולחצו על ״שמירת חשבון״. לצד הכתובת לחצו על ״אימות מול Google״. בחרו בחשבון שיצר את החיבור ואשרו גישה לקריאה בלבד. סיסמה מזינים רק באתר Google. אין לשתף קובצי חיבור או אסימוני גישה. לפני הסריקה הראשונה פתחו ״חשבונות Gmail״, עברו ל״מאגר עמותות״ ולחצו על ״עדכון מאגר״ ובדקו את מספר העמותות ואת מועד העדכון. אם ההורדה נכשלה, פתחו ״ייבוא ידני מקובץ CSV״ ובחרו את הקובץ הממשלתי המלא. הסריקות משתמשות בעותק המקומי. האוטומציה היומית מרעננת אותו אחרי שבעה ימים ללא בדיקת זכאות גורפת.</p>${shot('accounts','חשבונות Gmail')}</li>
 <li><b>בוחרים שנה וסורקים</b><p>סגרו דוחות פתוחים ב־Excel. בחרו למעלה ״שנת מס״. במסך ״סריקת Gmail״ בחרו ״סריקה שנתית מלאה״ ותיבה אחת או ״כל התיבות יחד״. לחצו על ״הצגת תכנית סריקה״ ואז על ״אישור והפעלת סריקה״. החיפוש לפי שנת קבלת ההודעה. אם הקבלה הגיעה באיחור, בדקו גם את השנה הבאה.</p>
 <p>בעדכון שוטף בחרו ״עדכון מצטבר״. כל התיבות המחוברות נבחרות יחד. בתכנית תראו טווח נפרד לכל תיבה. בלי תאריך שמור מתחילים ב־1 בינואר השנה לפי השעון של התיבה. רק ההפעלה שומרת את הבחירה. בעדכונים הבאים החיפוש חופף עד 48 שעות וממשיך גם במעבר שנה. לחיפוש מוקדם יותר בחרו תיבה אחת ופתחו ״הגדרות מתקדמות״. בזמן סריקה אפשר לעבור בין המסכים ולקרוא דוחות שמורים. אם הדפדפן נסגר, פתחו שוב דרך start.cmd. השאירו את חלון התוכנה פתוח.</p>${shot('scan','תכנית סריקה')}</li>
 <li><b>עוברים על ״מרכז בדיקה״</b><p>בחרו תיבת מקור לסינון שתי הרשימות. ב״לבדיקה״ נמצאים מסמכים שכבר התקבלו ודורשים בירור. פתחו את ה־PDF והשוו למקור לפני תיקון. ב״הודעות לטיפול״ עשויות להיות קבלות על תרומות, בקובץ מצורף או בקישור. ההודעה עצמה אינה נספרת כתרומה.</p>
 <p>פתחו את ההודעה המקורית ב־Gmail ובדקו שזו קבלה על תרומה. אם היא חסרה בדוח, הורידו את קובץ ה־PDF והוסיפו אותו דרך ״העלאת קבלות ידנית״. ״ממתין לבדיקה״, ״להורדה״ ו״הורד״ משאירים אותה בתור. רק לאחר שווידאתם שהקבלה נקלטה בדוח המאוחד, חזרו להודעה ובחרו ״נקלט״. אם הקבלה כבר בדוח, גם מהעלאה ידנית, סמנו ״כבר קיים״. אם אין קשר לתרומה סמנו ״לא רלוונטי״. לחצו על ״שמירה״. הודעות שטופלו נשמרות ב״היסטוריה״.</p></li>
 <li><b>העלאת קבלות ידנית</b><p>העלאה ידנית משלימה את הסריקה ב־Gmail. הורדתם קבלה מאתר או מקישור בהודעה? קיבלתם PDF ב־WhatsApp או מצאתם קובץ ישן? שמרו אותו במחשב, פתחו ״העלאת קבלות ידנית״, בחרו בקבצים ולחצו על ״קליטה ועדכון הדוח המאוחד״.</p></li>
 <li><b>אוטומציה ועדכונים</b><p>לאחר עדכון מצטבר ראשון לכל תיבה, בחרו ״שעה מקומית״ ולחצו על ״הפעלת עדכון אוטומטי״. בדקו את הרשימה לפני האישור. אחרי הוספת תיבה חדשה נדרש עדכון מצטבר ידני לפני שהתזמון יוכל להמשיך לכל התיבות. השאירו את המחשב פועל ואת חשבון Windows מחובר. אפשר לנעול את המסך ולסגור את היישום והדפדפן. בדקו את התוצאה ואת ההפעלה הבאה באמצעות ״רענון״.</p></li>
 <li><b>בודקים את הסכום</b><p>ב״סקירה שנתית״ אפשר לסנן לפי מקור. ב״דוחות וייצוא״ תמצאו דוח לכל תיבה, דוח לקליטה ידנית ורשימת הודעות אפשריות. הדוח המאוחד מציג את תרומות הבית אחרי איחוד כפילויות. אין לחבר את סכומי דוחות המקור.</p></li>
 <li><b>מתקנים קבלה ובודקים זכאות</b><p>במרכז הבדיקה פתחו את המקור והשוו את הסכום והתאריך. למספר חסר בחרו ״בדיקת מספר״ וחפשו לפי שם או מספר. למספר מזוהה בחרו ״בירור ליום״ ובדקו שהאישור מכסה את יום התרומה. אם הבירור אינו מכסה את יום התרומה, בחרו את מסמך האישור הרשמי והעתיקו ממנו את המספרים ואת טווח התאריכים. השוו את התצוגה המקדימה למקור לפני האישור. אחרי שמירה הדוחות מתעדכנים מקומית. אם הפרסום ממתין, סגרו את Excel ולחצו על ״המשך פרסום מקומי״.</p></li>
 <li><b>בודקים דיווח משנת 2026</b><p>ב״סקירה שנתית״ לחצו על ״בדיקת תרומות שדורשות טיפול״. השוו את הקבלה ל<a target="_blank" rel="noopener" href="https://www.gov.il/he/service/personal_area_taxes">אזור האישי של רשות המסים</a>. בעמודת ״דיווח דיגיטלי״ פתחו את המצב, בחרו ״אומת באזור האישי״ רק לאחר התאמה ולחצו על ״שמירה״. היעדר מספר מחייב בדיקה ואינו פוסל קבלה. תיבת המקור אינה הוכחה לזהות התורם. אישור סעיף 46 נבדק בנפרד.</p></li>
 <li><b>מכינים תיק</b><p>לחצו על ״הכנת תיק להגשה״, בדקו למי שייכת כל קבלה והסירו סימון מקבלות שאינן מיועדות להגשה. לחצו על ״יצירת תיק חדש״ ואז על ״פתיחת התיקייה״. דוח Excel כולל את כל השנה. רק קובצי ה־PDF שבתיקיית ״להגשה״ נבחרו. אל תצרפו קבצים מתיקיית ״לבירור בלבד״. כל תיק נשמר בתיקיית שנת המס עם תאריך ושעה. ב״דוחות וייצוא״ תמצאו את ״היסטוריית הגשות״ לכל השנים.</p>${shot('submit','בחירת קבלות להגשה')}</li>
 </ol>`+(state.setup?'':btn('connect','מעבר לחשבונות Gmail','accounts',true)))
}
const qualityLabels={registration_problem:'מספר עמותה חסר או לא תקין',organization_conflict:'סתירה בזיהוי עמותה',unidentified_organization:'עמותה לא מזוהה',
 queue_mismatch:'התור אינו תואם לדוח',ownership_mismatch:'שיוך מקור לא חד־משמעי',source_path_or_hash:'קובץ חסר, שונה או משויך לכמה נתיבים',
 actionable:'קבלות ייחודיות לתיקון',duplicate_groups:'קבוצות כפילות לבדיקה',duplicate_rows:'שורות בקבוצות כפילות',
 identifier_conflict:'מספר שונה מהמקור',ambiguous_or_conflicting:'מספר סותר או לא חד־משמעי',unreadable_pdf:'המסמך אינו קריא',
 no_explicit_number:'אין מספר מפורש במקור',multiple_amounts:'כמה סכומים במסמך',catalog_mismatch:'אי התאמה לקטלוג',
 source_identity_mismatch:'פרטי התרומה אינם תואמים למקור',additional_evidence_mismatch:'נדרש אימות פרטים נוספים'}
let qualityWork
const qualityBackoff=[300,600,1200,2400,4800,8000]
const qualityCurrent=(view,year)=>state===view&&$('year').value===year&&!viewLoad
const qualityAvailable=()=>page==='home'&&!busy&&!running&&!foregroundRequests&&!document.querySelector('dialog[open],.finding details[open]')
function loadQuality(){
 if(qualityWork||!state?.revision||!state.publicationTrusted||state.publicationPending||
    !state.rows.length||state.qualityChecked||!qualityAvailable()||!qualityCurrent(state,displayedYear))return
 const view=state, year=displayedYear
 qualityWork=inspectQuality(view,year).finally(()=>{
  qualityWork=null
  if(state!==view)loadQuality()
 })
}
async function inspectQuality(view,year){
 const request={year:+year,revision:view.revision,reuse:view.reuseQuality}
 let groups,failure
 try{
  for(let attempt=0;;attempt++){
   if(!qualityCurrent(view,year)||!qualityAvailable())return
   try{
    qualityRequest=api('quality',request)
    groups=await qualityRequest
    break
   }catch(error){
    if(!error.dispatcherBusy||attempt===qualityBackoff.length)throw error
   }finally{qualityRequest=null}
   await new Promise(resolve=>setTimeout(resolve,qualityBackoff[attempt]+Math.random()*150))
  }
 }catch(err){failure=err}
 if(!qualityCurrent(view,year))return
 try{
  // Check again after delivery: another tab may have published while this response was in flight.
  const latest=await api('view',{year:+year,verifyQuality:true})
  if(!qualityCurrent(view,year))return
  if(latest.revision!==view.revision||!latest.publicationTrusted||latest.publicationPending){
   await refresh(true)
   return
  }
  if(failure)throw failure
  const incomplete=groups.find(g=>g.counts.incomplete)
  view.qualityWarning=incomplete&&(incomplete.block||'חלק מהדוחות לא נבדקו. התוצאות חלקיות')
  const findings=new Map()
  for(const g of groups)for(const r of g.rows)findings.set(JSON.stringify([g.account,r.publication]),r)
  for(const r of view.rows)r.issues=r.sources.map(([a,p])=>findings.get(JSON.stringify([a,p]))).filter(Boolean)
 }catch(err){
  if(!qualityCurrent(view,year))return
  view.qualityWarning='בדיקת האיכות לא הושלמה. '+(failure||err).message
 }
 if(!failure?.dispatcherBusy)view.qualityAt=Date.now()
 view.qualityChecked=true
 if(!$('receipts'))return
 if(document.querySelector('.finding details[open]')){
  view.qualityPendingDraw=true
  drawQualityWarning()
 }else draw()
}
function orgIssue(r){
 if(r.issues)return r.issues.some(x=>x.issues.some(k=>!['missing_source','registry_unavailable','issuer_unverified'].includes(k)))
 return ['invalid','unidentified'].includes(r.eligibility)||r.org==='ללא שם'
}
function matchesIssue(r,filter=$('issue').value){
 switch(filter){
  case 'missing':return !r.receipt.trim()
  case 'org':return orgIssue(r)
  case 'action':return r.issues?.some(x=>x.actionable)
  case 'pdf':return r.issues?.some(x=>x.issues.includes('missing_source'))
  case 'duplicate':return r.issues?.some(x=>x.duplicate)
  default:return true
 }
}
function numberButton(r){
 const issue=r.issues?.[0],missing=!r.receipt.trim()
 const single=r.sources.length===1&&r.sources[0][2]&&!r.sources[0][2].includes(',')
 const review=issue?.identifier_conflict||issue?.reason==='ambiguous'
 const actions=[]
 if(single&&issue?.duplicate&&r.sources[0][0]!=='manual'&&!issue.block?.endsWith('_mismatch'))
  actions.push('<button class="link" data-duplicate-review="'+esc(r.id)+'">בדיקת כפילות</button>')
 if(missing||review||$('issue').value==='manualNumber'){
  if(single&&issue?.edit_token&&issue.reason!=='cross_account_review'&&state.revision&&state.publicationTrusted!==false)
   actions.push('<button class="link" data-number="'+esc(r.id)+'">'+(missing?'השלמת מספר':'בדיקת מספר')+'</button>')
  else{
   const reason=!single?'מקורות מרובים • בדיקה נפרדת':issue?.explanation||
    (issue?.reason==='cross_account_review'?'חשד לכפילות בין חשבונות':qualityLabels[issue?.detail])||
    (review?'מספרים סותרים במקור':'נדרש אימות המקור והדוח המאוחד')
   actions.push('<small>'+esc(reason)+'</small>')
  }
 }
 return actions.join('<br>')
}
async function numberDialog(row){
 const request={id:row.id,revision:state.revision,year:+$('year').value}
 const p=await api('number-preview',request)
 const [account,focus]=row.sources[0]
 if(p.token&&row.issues?.[0]?.duplicate&&account!=='manual'){
  let plan
  try{plan=await api('duplicate-preview',{account,focus,year:request.year})}
  catch(err){p.pairWarning=err.message}
  const pair=plan?.candidates?.find(c=>c.number===p.suggestion)
  if(pair){
   const findings=state.rows.filter(r=>r.sources.length===1&&r.sources[0][0]===account).flatMap(r=>r.issues||[])
   const tokens=pair.hashes.map(sha=>findings
    .find(issue=>issue.sha===sha&&issue.number===pair.number)?.token)
   if(tokens.includes(p.token)&&tokens.every(Boolean))p.pair={...pair,tokens}
  }
 }
 if(request.year!==+$('year').value||request.revision!==state.revision||page!=='home')return
 const dialog=document.createElement('dialog')
 dialog.innerHTML='<div class="stack"><h2>תיקון מספר קבלה</h2>מספר נוכחי • '+identifierText(row.receipt||'חסר')+
  btn('numberPdf','פתיחת ה־PDF המקורי')+'<p>חילוץ מהמקור • '+identifierText(p.suggestion||'אין הצעה חד־משמעית')+
  (p.token?' • אומת מול פרטי התרומה':' • נדרש אימות ידני')+'</p>'+
  (p.pairWarning?'<p>לא ניתן לבדוק את הזוג. '+esc(p.pairWarning)+'</p>':'')+
  (p.detail?esc(qualityLabels[p.detail]||p.detail):'')+
  field('מספר לפי המקור','<input dir="ltr" maxlength="64" id="numberValue">')+
  '<p>שינוי ידני יירשם כהחלטת משתמש. איחוד כפילויות דורש אישור נפרד.</p>'+
  (p.pair?btn('numberPair','בדיקת שתי הקבלות יחד'):'')+
  btn('numberSave','אישור ושמירה','check',true)+btn('numberCancel','ביטול')+'</div>'
 document.body.append(dialog);dialog.showModal();dialog.onclose=()=>dialog.remove()
 $('numberValue').value=p.suggestion||row.receipt
 click('numberPdf',()=>openPdf({id:row.id,year:request.year}))
 click('numberCancel',()=>dialog.close())
 click('numberPair',async()=>{
  dialog.close()
  if(await comparePair(account,p.pair)!=='fill')return
  if(!confirm('לאשר את המספר '+p.pair.number+' בשתי הקבלות ללא איחוד?'))return
  lock(true)
  try{await api('history-fill',{account,year:request.year,tokens:p.pair.tokens})}finally{lock(false)}
  await refresh()
  await previewDuplicates(account,focus,true)
 })
 click('numberSave',async()=>{
  const value=$('numberValue').value.trim()
  const verified=p.token&&value===p.suggestion
  if(!value||value===row.receipt){
   $('numberValue').setCustomValidity('הזינו מספר חדש לפי המקור')
   $('numberValue').reportValidity()
   $('numberValue').oninput=()=>$('numberValue').setCustomValidity('')
   return
  }
  if(!confirm((verified?'אישור חילוץ מהמקור':'אישור הזנה ידנית')+' • '+value+'?'))return
  dialog.close();lock(true)
  try{
   if(verified)await api('history-fill',{year:request.year,account:row.sources[0][0],tokens:[p.token]})
   else await api('number-save',{...request,token:p.edit_token,value})
  }finally{lock(false)}
  await refresh()
  message('המספר נשמר')
  if(account!=='manual')await previewDuplicates(account,focus,true)
 })
}
function receiptList(){
 return card('<div class="line"><h2>קבלות לפי מקור</h2><span class="tag" id="found"></span></div><div class="actions">'+
 field('בדיקת קבלות','<select id="issue"><option value="">הכול</option><option value="manualNumber">תיקון מספר ידני</option><option value="missing">מספר קבלה חסר</option><option value="org">בעיית עמותה</option><option value="action">דורש תיקון</option><option value="pdf">מקור חסר או לא מאומת</option><option value="duplicate">חשד לכפילות</option></select>')+
 field('חיפוש','<input id="query" placeholder="עמותה, מספר או תאריך">')+
 field('סעיף 46','<select id="approval"><option value="">הכול</option><option value="yes">מאושר</option><option value="no">לבירור</option></select>')+
 (state.creditInfo.year>=2026?field('דיווח דיגיטלי','<select id="digitalFilter"><option value="">הכול</option><option value="number">זוהה מספר דיווח</option><option value="attention">נדרש אימות</option><option value="confirmed">אומת באזור האישי</option></select>'):'')+
 field('מיון','<select id="sort"><option value="date">החדשות תחילה</option><option value="amount">סכום גבוה תחילה</option><option value="org">שם העמותה</option></select>')+'</div><p id="qualityWarning" class="hint" role="alert" hidden></p><div class="scroll" id="receipts"></div>')
}
function drawQualityWarning(){
 const warning=$('qualityWarning'), text=state.qualityWarning||''
 if(warning.textContent!==text)warning.textContent=text
 warning.hidden=!text
}
function draw(){
 state.qualityPendingDraw=false
 drawQualityWarning()
 const rows=filtered().filter(r=>matchesIssue(r)).filter(matchesFinding).filter(r=>[r.org,r.number,r.receipt,r.tax,...r.sources.map(x=>accountLabel(x[0])),r.day,r.money].join(' ').toLowerCase().includes($('query').value.trim().toLowerCase())&&(!$('approval').value||r.eligible===($('approval').value==='yes')))
 rows.sort((a,b)=>$('sort').value==='org'?a.org.localeCompare(b.org,'he'):$('sort').value==='amount'?b.money-a.money:b.iso.localeCompare(a.iso))
 $('found').textContent=rows.length+' קבלות'
 for(const option of $('issue').options){
  if(!['missing','duplicate','action'].includes(option.value))continue
  option.dataset.label??=option.text
  option.text=option.dataset.label+' ('+filtered().filter(r=>matchesIssue(r,option.value)).length+')'
 }
 $('receipts').innerHTML=table(['עמותה ומספר','קבלה','תאריך','סכום','תיבת מקור או העלאה','סעיף 46',...(state.creditInfo.year>=2026?['דיווח דיגיטלי']:[]),'מקור ותיקון'],rows.map(r=>[
 '<b>'+esc(r.org)+'</b>'+(orgIssue(r)?' • לבדיקה':'')+'<br><small>'+identifierText(r.number)+'</small>',identifierText(r.receipt)+(r.manualReceipt?' <small>הוזן ידנית</small>':'')+'<br>'+numberButton(r),identifierText(r.day),identifierText(price(r.money)),r.sources.map(x=>display(x[0])).join(', ')+(r.sources.some(x=>x[0]==='manual')?'<br><small>תורם: '+esc(r.donor||'לא ידוע')+'</small>':''),
 '<span class="pill '+(r.eligible?'yes':'')+'">'+esc(eligibilityLabel(r))+'</span>'+eligibilityAction(r)+proofs(r.proof),...(state.creditInfo.year>=2026?[findingCell(r)]:[]),
 pdfButton(r.id)+issuerButtons(r)]),'אין קבלות תואמות')
 if(running||busy||viewLoad)lock(busy)
}
function filtered(){return state.rows.filter(r=>!source||r.sources.some(x=>x[0]===source))}
function eligibilityLabel(row){
 return ({invalid:'מספר חסר או לא תקין',unidentified:'המספר לא נמצא במאגר',unknown:'לא ידוע • נדרשת ראיה לתאריך',
  approved:row.eligible?'אישור המכסה את התרומה':'יש ראיית אישור • נדרש אימות הדוח',denied:'שלילה מפורשת לתאריך התרומה'})[row.eligibility]||row.status
}
function issuerButtons(row){
 if(!orgIssue(row)||row.sources.length!==1||!row.sources[0][2]||row.sources[0][2].includes(','))return ''
 return row.sources.map(([a,p,h])=>h.split(',').map(sha=>'<button class="link" data-sha="'+esc(sha)+'" data-account="'+esc(a)+'">בדיקת מספר • '+display(a)+'</button>').join('')).join('')
}
function eligibilityAction(row){
 return row.eligibility==='unknown'?'<button class="link" data-history="'+esc(row.id)+'">בירור ליום '+esc(row.day)+'</button>':''
}
function proofs(items){
 return items.length?'<details><summary>מקור ותקופות</summary>'+items.map(e=>'<p>'+esc(e.source_url)+' • '+esc(e.retrieved_at.slice(0,10))+
  (e.tax_file_number?' • תיק '+esc(e.tax_file_number):'')+'</p>'+['approval_periods','denial_periods'].map((key,i)=>
  (e[key]||[]).map(p=>'<p>'+(i?'שלילה':'אישור')+' <bdi>'+esc(p.join(' – '))+'</bdi></p>').join('')).join('')).join('')+'</details>':''
}
async function publishReview(action,data={}){
 lock(true);message('בודקים את המקור ומעדכנים את הדוחות המקומיים…')
 try{
  const result=await api(action,data)
  if(result.years?.length===1)$('year').value=String(result.years[0])
  await refresh()
  message(result.detail||(result.notSaved?'השמירה לא הושלמה. בדקו את המסמך מחדש.':
   result.years?.length?'הפרסום הושלם בדוחות המקור ובדוח המאוחד • '+result.years.join(', '):'ההחלטה נשמרה'),!!result.notSaved)
 }catch(err){
  await refresh()
  if(state.publicationPending){go('review');throw Error('הטיפול ממתין לפרסום. '+err.message)}
  throw err
 }finally{lock(false);window.scrollTo(0,0)}
}
async function openPdf(data){
 const win=window.open('about:blank','_blank')
 let raw
 try{raw=await api('pdf',data)}catch(err){win?.close();throw err}
 const url=URL.createObjectURL(new Blob([raw],{type:'application/pdf'}))
 const link=document.createElement('a');link.href=url;link.download='receipt.pdf'
 if(win){win.opener=null;win.location.replace(url)}else link.click()
 setTimeout(()=>URL.revokeObjectURL(url),60000)
}
async function issuerDialog(d){
 const request={sha:d.sha,account:d.account,year:d.year||+$('year').value}
 const p=await api('proposal',{...request,selected:d.issuer})
 const dialog=document.createElement('dialog')
 dialog.innerHTML='<div class="stack"><h2>השוואה לקבלה המקורית</h2>'+btn('issuerPdf','פתיחת ה־PDF של המקור')+
  '<p>בדקו את הכותרת ואת המספר המודפס. אפשר לאשר רק התאמה הנתמכת במסמך ובמאגר.</p>'+
  field('חיפוש לפי שם או מספר','<input id="issuerQuery">')+btn('issuerFind','חיפוש במאגר')+
  '<div id="issuerList"></div><div role="status" id="issuerChoice"></div>'+btn('closeIssuer','סגירה')+'</div>'
 document.body.append(dialog);dialog.showModal();dialog.onclose=()=>dialog.remove()
 click('closeIssuer',()=>dialog.close())
 click('issuerPdf',()=>openPdf(request))
 const show=(choice,selected)=>{
  $('issuerChoice').innerHTML='<p>במסמך • '+esc(choice.issuer)+' <bdi>'+esc(choice.before)+'</bdi></p><p>במאגר • '+esc(choice.name)+' <bdi>'+esc(choice.value)+'</bdi></p>'+btn('confirmIssuer','בדקתי את המקור ואני מאשר את התיקון','check',true)
  click('confirmIssuer',async()=>{
   dialog.close()
   await publishReview('correct',{...request,selected,value:choice.value,fingerprint:choice.fingerprint})
  })
 }
 if(!p.search)show(p,d.issuer)
 else $('issuerChoice').textContent='אין הצעה יחידה. חפשו מועמד ובדקו את התאמתו.'
 click('issuerFind',async()=>{
  $('issuerChoice').textContent=''
  const list=await api('search',{query:$('issuerQuery').value})
  $('issuerList').innerHTML=list.map(([n,name])=>'<button data-candidate="'+esc(n)+'">'+esc(name)+' • '+esc(n)+'</button>').join('')||'אין תוצאות'
  for(const b of $('issuerList').querySelectorAll('button'))b.onclick=async()=>{
   const selected=b.dataset.candidate
   $('issuerChoice').textContent='בודקים התאמה…'
   try{show(await api('proposal',{...request,selected}),selected)}
   catch(e){$('issuerChoice').textContent=e.message}
  }
 })
}
function pdfButton(id,review=false){return '<button data-pdf="'+esc(id)+'" data-review="'+review+'">PDF</button>'}
function submitPage(){
 if(lastPackage)return card('<span class="tag">התיק הוכן בהצלחה</span><h2>'+lastPackage.count+' קבלות להגשה • '+price(lastPackage.total)+'</h2><p>'+lastPackage.excluded+' קבלות לבירור נשמרו בנפרד. אין לצרף אותן להגשה.</p><bdi>'+esc(lastPackage.path)+'</bdi>'+btn('openPackage','פתיחת התיקייה','report',true)+btn('backHome','חזרה לסקירה','home'))+historyPanel()
 const rows=state.rows.filter(r=>r.eligible)
 return card('<h2>בחירת קבלות מכל המקורות • '+$('year').value+'</h2><p>כל תרומה נספרת פעם אחת. הדוח כולל את כל השנה ומסמן את הבחירה. קבלות שלא אושרו נשמרות בנפרד לבירור בלבד. לפני הגשה בדקו למי שייכת כל תרומה.</p>'+
 '<div class="scroll">'+table(['להגשה','עמותה','תאריך','סכום','קבלה'],rows.map(r=>['<input type="checkbox" checked class="pick" value="'+esc(r.id)+'" aria-label="'+esc(r.org)+'">',esc(r.org),identifierText(r.day),identifierText(price(r.money)),pdfButton(r.id)]),'אין קבלות עם אישור בתוקף. בדקו את הדוח והאסמכתאות.')+'</div>'+
 (rows.length?'<b id="picked"></b>'+btn('prepare','יצירת תיק חדש','report',true):'')+btn('reports','קבצים ודוחות','report'))
}
function evidenceCenter(){
 const unresolved=state.rows.filter(r=>['unknown','invalid','unidentified'].includes(r.eligibility)&&
  (!reviewSource||r.sources.some(([a])=>a===reviewSource)))
 return card('<h2>זיהוי עמותה ובירור זכאות לפי תאריך</h2><p>רישום עמותה אינו מוכיח אישור לפי סעיף 46. היעדר אישור נוכחי אינו שלילה היסטורית.</p>'+
  '<p><a href="https://www.gov.il/he/service/confirmation-of-donations" target="_blank" rel="noopener noreferrer">סימולטור רשות המסים</a> • <a href="https://data.gov.il/he/datasets/ministry_of_justice/moj-amutot" target="_blank" rel="noopener noreferrer">מרשם העמותות</a></p>'+
  table(['עמותה','תאריך','סכום','מצב','טיפול'],unresolved.map(r=>[esc(r.org)+' '+identifierText(r.number),identifierText(r.day),identifierText(price(r.money)),esc(eligibilityLabel(r))+proofs(r.proof),pdfButton(r.id)+issuerButtons(r)+eligibilityAction(r)]),'אין בירורים פתוחים לשנה ולמקור שנבחרו')+
  '<section class="stack" id="historical" hidden><h3 id="historyTitle"></h3><p>בדיקה רשמית משתמשת במטמון ועשויה לשלוח לרשות המסים את מספר העמותה בלבד.</p>'+
  btn('checkDate','בדיקה רשמית לתאריך התרומה','check')+
  '<h3>ייבוא אישור היסטורי</h3><p>1. אם הבדיקה אינה מכסה את יום התרומה, פתחו את <a href="https://www.gov.il/he/service/confirmation-of-donations" target="_blank" rel="noopener noreferrer">סימולטור רשות המסים</a>. שמרו את המקור במחשב. בדקו בעצמכם את מקור המסמך ואת תוכנו. היישום בודק את הנתונים ומחשב טביעת קובץ, ואינו מאמת חתימת מנפיק.</p>'+
  field('מסמך רשמי מקורי עד 20 MB','<input type="file" id="proofDocument">')+
  field('כתובת המקור הממשלתי בלי פרטי התחברות או פרמטרים','<input id="proofUrl" type="url" placeholder="https://…" dir="ltr">')+
  field('מתי התקבל המסמך לפי השעון המקומי','<input type="datetime-local" id="proofTime">')+
  '<p>2. העתיקו מהאישור את שני המספרים בנפרד. אם השיוך אינו ברור, עצרו ובדקו את המקור.</p>'+
  field('מספר עמותה באישור','<input id="proofNumber" dir="ltr" inputmode="numeric" maxlength="9">')+
  field('מספר תיק מס הכנסה באישור','<input id="taxFile" dir="ltr" inputmode="numeric" maxlength="9">')+
  '<p>3. הוסיפו רק תקופות מפורשות באישור. היעדר תוצאה אינו שלילה. לפחות תקופה אחת צריכה לכלול את יום התרומה.</p><div class="stack" id="intervals"></div>'+
  btn('addPeriod','הוספת תקופה')+btn('proofPreview','בדיקה ותצוגה לפני שמירה','check',true)+'</section>'+
  field('חיפוש במאגר לפי שם או מספר','<input id="lookup">')+btn('findOrg','חיפוש במאגר','review')+'<div id="matches"></div>'+
  field('מקור לבדיקה מחדש','<select id="recheckAccount">'+options()+'</select>')+'<small>הבדיקה הנוספת עשויה לשלוח מספרי עמותות לרשות המסים.</small>'+btn('recheck','בדיקה מחדש לפי תאריכי התרומות','check'))
}
let reviewSource=''
function reviewCounts(){
 return '<div class="reviewCounts" role="group" aria-label="סינון לפי מקור">'+
  ['',...state.accounts,'manual'].map(a=>{
   const docs=state.review.filter(r=>!a||r[0]===a).length
   const msgs=state.potential.filter(r=>!r[5]&&(!a||r[6]===a)).length
   return '<button data-filter="'+esc(a)+'" aria-pressed="'+(a===reviewSource)+'"><bdi>'+
    (a?display(a):'כל המקורות')+'</bdi><small>לבדיקה '+docs+' • הודעות לטיפול '+msgs+'</small></button>'
  }).join('')+'</div>'
}
function reviewBody(reasons){
 if(reviewSource!=='manual'&&!state.accounts.includes(reviewSource))reviewSource=''
 const manual=tab==='review'
 const docs=state.review.filter(r=>!reviewSource||reviewSource===r[0])
 const items=state.potential.filter(r=>!reviewSource||reviewSource===r[6])
 const rows=items.filter(r=>r[5]===(tab==='history'))
 const statuses=['ממתין לבדיקה','להורדה','הורד','נקלט','כבר קיים','לא רלוונטי']
 const coverage=(state.sourceCoverage||[]).filter(c=>!reviewSource||reviewSource===c.account)
 const coveragePanel=coverage.length?card('<h3>כיסוי דוחות המקור לשנת '+esc(coverage[0].year)+'</h3>'+
  coverage.map(c=>'<p><bdi>'+display(c.account)+'</bdi> — '+(c.expected?
   'דוח מקור חסר. בדקו את דוח השנה והגיבוי לפני המשך הטיפול.':
   'אין דוח לשנה זו ולא נמצא תיעוד לפרסום קודם. אין כאן קבלה שממתינה לתיקון.')+'</p>').join('')):''
 return coveragePanel+(state.publicationPending?card('<h2>טיפול ממתין לפרסום</h2><p>סגרו קובצי Excel פתוחים ובדקו שהמקורות זמינים. אין צורך בסריקת דואר נוספת.</p>'+btn('resumeReview','המשך פרסום מקומי','check',true)):'')+card(reviewCounts()+'<div class="tabs">'+btn('reviewTab','לבדיקה • '+docs.length)+btn('potTab','הודעות לטיפול • '+items.filter(r=>!r[5]).length)+btn('historyTab','היסטוריה')+'</div><small>'+(manual?'מסמכים שהתקבלו ודורשים בירור. התור כולל גם מסמכים משנים אחרות.':'ההודעות עשויות לכלול קבלה על תרומה. פתחו את ההודעה המקורית ב־Gmail ובדקו את הקבלה. אם היא חסרה בדוח, הורידו את ה־PDF והוסיפו אותו דרך ״העלאת קבלות ידנית״. רק אחרי קליטה מוצלחת חזרו לכאן, בחרו ״נקלט״ ולחצו על ״שמירה״. לקבלה שכבר הייתה בדוח בחרו ״כבר קיים״.')+'</small><div id="reviewTable" class="scroll">'+
 (manual?table(['מקור','סיבה','מסמך'],docs.map(([a,why,ref,handle,sha,duplicate,donor])=>[display(a)+(a==='manual'?'<br><small>תורם: '+esc(donor||'לא ידוע')+'</small>':''),esc(reasons[why]||'יש להשוות למקור לפני הכללה בדוח'),(handle?pdfButton(handle,true):esc(ref))+(sha&&handle?'<button data-decide="'+esc(sha)+'" data-account="'+esc(a)+'" data-reason="'+esc(why)+'">טיפול במסמך</button>':'')+(duplicate?'<button data-duplicate="'+esc(duplicate)+'">אישור עותק זהה</button>':'')+(a==='manual'&&why==='missing_or_ambiguous_date_or_amount'?'<button data-retry="'+esc(ref)+'">ניסיון זיהוי חוזר</button>':'')]),'אין פריטים לבדיקה'):
 table(['תאריך','מקור','הודעה','מצב טיפול'],rows.map(([day,title,status,n,url,done,a])=>[identifierText(day),display(a),url?'<a target="_blank" rel="noopener" href="'+esc(url)+'">'+esc(title||'פתיחה ב־Gmail')+'</a>':esc(title),
 '<select aria-label="מצב טיפול" id="status'+n+'">'+(statuses.includes(status)?'':'<option selected disabled>'+esc(status)+'</option>')+statuses.map(s=>'<option '+(s===status?'selected':'')+'>'+s+'</option>').join('')+'</select><button data-treat="'+n+'">שמירה</button>']),'אין הודעות להצגה'))+'</div>'+btn('reports','מעבר לדוחות','report'))+evidenceCenter()
}
function bindTools(){
 showHistory()
 click('connect',()=>go('accounts'))
 click('goAutomatic',()=>go('automation'))
 click('backHome',()=>go('home'))
 click('openPackage',()=>api('folder',{kind:'package',name:lastPackage.path.split(/[\\/]/).pop()}))
 for(const kind of ['receipts','reports','exports'])click('open'+kind,()=>api('folder',{kind}))
 if($('query')){
  for(const id of ['query','sort','approval'])$(id).oninput=draw
  $('issue').onchange=draw
  if($('digitalFilter')){
   $('digitalFilter').oninput=draw
   click('attention',()=>{$('query').value='';$('approval').value='';$('digitalFilter').value='attention';draw();$('digitalFilter').scrollIntoView({block:'center'})})
  }
  $('source').onchange=()=>{source=$('source').value;render()}
  draw()
 }
 if($('picked')){
  const picks=()=>[...document.querySelectorAll('.pick:checked')].map(x=>x.value)
  const update=()=>{const ids=picks();$('picked').textContent=ids.length+' קבלות • '+price(state.rows.filter(r=>ids.includes(r.id)).reduce((n,r)=>n+r.money,0))}
  document.querySelectorAll('.pick').forEach(x=>x.onchange=update);update()
  click('prepare',async()=>{
   lock(true);message('מתבצע אימות של הקבלות והדוח…')
   try{lastPackage=await api('package',{selection:picks(),revision:state.revision});if(page==='submit'){render();window.scrollTo(0,0)}else message('התיק מוכן. פתחו את ״הכנת תיק להגשה״ כדי לראות אותו.')}finally{lock(false)}
  })
 }
 for(const account of state.accounts){
  click('rename-'+account,async()=>{await api('rename',{account,name:$('name-'+account).value});await refresh()})
  click('disconnect-'+account,async()=>{
   if(confirm('למחוק את ההרשאה המקומית? הקבלות והדוחות יישמרו. לביטול מלא הסירו הרשאה גם ב־Google.')){await api('disconnect',{account});await refresh()}
  })
 }
 click('findOrg',async()=>{
  const list=await api('search',{query:$('lookup').value})
  $('matches').innerHTML=list.map(([n,name])=>'<p>'+esc(name)+' • '+esc(n)+'</p>').join('')||'אין תוצאות. בדקו את השם או עדכנו את המאגר.'
 })
 click('resumeReview',()=>publishReview('publish-review'))
 const dateTarget=()=>{
  const box=$('historical')
  return {number:box.dataset.number,day:box.dataset.day}
 }
 click('checkDate',()=>publishReview('check-date',dateTarget()))
 function addPeriod(){
  const row=document.createElement('fieldset')
  row.className='stack'
  row.innerHTML='<legend>תקופת זכאות</legend>'+field('תוצאה במסמך','<select><option value="">בחרו</option><option value="approval_periods">אישור</option><option value="denial_periods">שלילה מפורשת</option></select>')+
   field('מתאריך','<input type="date">')+field('עד תאריך כולל','<input type="date">')+'<button type="button">הסרת תקופה</button>'
  row.querySelector('button').onclick=()=>row.remove()
  $('intervals').append(row)
 }
 click('addPeriod',addPeriod)
 click('proofPreview',async()=>{
  const doc=$('proofDocument').files[0],target=dateTarget(),taxFile=$('taxFile').value.trim()
  if(!doc||!doc.size||doc.size>20*1024*1024)throw Error('בחרו מסמך מקור עד 20 מגה בייט')
  if($('proofNumber').value.trim()!==target.number||!/^\d{9}$/.test(taxFile))throw Error('בדקו את מספר העמותה מול הקבלה ואת תשע הספרות של תיק המס')
  const received=new Date($('proofTime').value)
  if(!Number.isFinite(received.getTime())||received>Date.now()||Date.now()-received>=90*86400000)throw Error('הזינו מועד קבלה נכון מהימים האחרונים. מסמך שהתקבל לפני 90 יום או יותר דורש בירור מחודש')
  const proofData={registration_number:target.number,tax_file_number:taxFile,source_url:$('proofUrl').value.trim(),
   retrieved_at:received.toISOString(),verification:'operator_attested_official_intervals',approval_periods:[],denial_periods:[]}
  let covered=false
  for(const row of $('intervals').children){
   const kind=row.querySelector('select').value,[from,to]=Array.from(row.querySelectorAll('input'),i=>i.value)
   if(!kind||!from||!to||from>to)throw Error('בחרו תוצאה ותאריכי התחלה וסיום תקינים לכל תקופה')
   proofData[kind].push([from,to])
   if(from<=target.day&&target.day<=to)covered=true
  }
  if(!covered)throw Error('אין תקופה המכסה את יום התרומה')
  const bytes=await doc.arrayBuffer()
  proofData.evidence_sha256=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('')
  const request={...target,taxFile,proofText:JSON.stringify(proofData),
   document:await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=reject;r.readAsDataURL(new Blob([bytes]))})}
  const periods=items=>items.map(([from,to])=>from+' עד '+to).join(', ')||'אין'
  const v=await api('evidence',request),proof=v.proof
  if(v.conflict&&!confirm('נמצאה סתירה לראיה קיימת. שמירת שתי הראיות עלולה להעביר קבלות מאושרות לבירור בכל השנים המושפעות. להמשיך?'))return
  if(confirm([v.name,proof.registration_number,'תיק '+proof.tax_file_number,proof.source_url,proof.retrieved_at,
   'תקופות אישור '+periods(proof.approval_periods),'תקופות שלילה '+periods(proof.denial_periods),
   'קבלות לעדכון '+v.count,'בדקתי את השיוך והתקופות במסמך הרשמי. לשמור ולפרסם?'].join('\n')))
   await publishReview('import-proof',{...request,attested:true,confirmConflict:v.conflict===true})
 })
 click('recheck',()=>begin('recheck',{account:$('recheckAccount').value}))
 $('content').onclick=guard(async e=>{
  const d=e.target.closest('button')?.dataset
  if(!d||busy||(running&&!d.pdf))return
  if(d.duplicateReview){
   const [account,focus]=state.rows.find(r=>r.id===d.duplicateReview).sources[0]
   return previewDuplicates(account,focus)
  }
  if(d.number){
   lock(true)
   try{await numberDialog(state.rows.find(r=>r.id===d.number))}finally{lock(false)}
   return
  }
  if(d.finding){
   const row=state.rows.find(r=>r.id===d.finding),box=e.target.closest('.finding')
   if(confirm('לשמור את מצב הדיווח לפי הבדיקה באזור האישי?')){
    await api('finding',{id:row.id,revision:state.revision,version:row.finding.version,portal:box.querySelector('.portal').value})
    await refresh();message('הממצאים נשמרו במחשב זה')
   }
   return
  }
  if(d.pdf)return openPdf(d.review==='true'?{review:d.pdf}:{id:d.pdf})
  if(d.history){
   const row=state.rows.find(r=>r.id===d.history)
   if(page!=='review'){reviewSource='';tab='review';go('review')}
   const box=$('historical')
   box.hidden=false
   box.dataset.number=row.number;box.dataset.day=row.iso
   $('historyTitle').textContent=[row.org,row.number,row.day,price(row.money)].join(' • ')
   for(const id of ['taxFile','proofNumber','proofUrl','proofTime','proofDocument'])$(id).value=''
   $('intervals').replaceChildren();addPeriod()
   box.scrollIntoView();return
  }
  if(d.decide){
   const dialog=document.createElement('dialog')
   const canEdit=['unverified_donation_date','missing_or_ambiguous_date_or_amount','ambiguous_donation_amount','invalid_donation_amount','invalid_donation_date'].includes(d.reason)
   dialog.innerHTML='<div class="stack"><h2>טיפול במסמך</h2><p>בדקו את ה־PDF לפני שמירה. ההחלטה תישמר בהיסטוריה.</p>'+(canEdit?field('תאריך התרומה','<input id="correctDate" type="date">')+field('סכום בקבלה','<input id="correctMoney" type="number" min="0.01" step="0.01">')+btn('saveFields','שמירת תיקון',null,true):'')+btn('dismissDoc','זה אינו מסמך תרומה')+btn('cancelEdit','ביטול')+'</div>'
   document.body.append(dialog);dialog.showModal()
   dialog.onclose=()=>dialog.remove()
   if(canEdit){
    const saved=state.review.find(r=>r[0]===d.account&&r[4]===d.decide)?.[7]
    $('correctDate').value=saved?.day||'';$('correctMoney').value=saved?.amount||''
   }
   click('cancelEdit',()=>dialog.close())
   const save=async dismiss=>{
    if(!dismiss&&(!$('correctDate').value||!$('correctMoney').value||!$('correctMoney').checkValidity()))return alert('בדקו את התאריך והסכום')
    if(!confirm(dismiss?'לסמן כמסמך שאינו תרומה?':'שמירת התיקון לפי הקבלה המקורית?'))return
    const request={sha:d.decide,account:d.account,reason:d.reason,dismiss}
    if(!dismiss)Object.assign(request,{date:$('correctDate').value,amount:$('correctMoney').value})
    dialog.close()
    await publishReview('review-fields',request)
   }
   click('dismissDoc',()=>save(true));click('saveFields',()=>save(false))
  }
  if(d.duplicate&&confirm('בדקתם שזהו עותק של קבלה שכבר נכללה בדוח? שני המקורות יישמרו.')){
   await api('duplicate',{sha:d.duplicate});await refresh()
  }
  if(d.retry){await api('retry',{ref:d.retry});await refresh()}
  if(d.treat){
   if($('status'+d.treat).selectedOptions[0].disabled)throw Error('בחרו מצב חדש או השאירו את המצב הקיים ללא שינוי')
   await api('treat',{account:state.potential.find(r=>r[3]===+d.treat)[6],row:+d.treat,status:$('status'+d.treat).value,revision:state.potentialVersion})
   await refresh();message('מצב הטיפול נשמר')
  }
  if(d.sha)await issuerDialog(d)
 })
}
function home(){
 const rows=filtered(), total=rows.reduce((n,r)=>n+r.money,0), approved=rows.reduce((n,r)=>n+(r.eligible?r.money:0),0)
 const sums=Array(12).fill(0);rows.forEach(r=>sums[r.month-1]+=r.money)
 const info=state.creditInfo
 const note=state.warning?'נדרש עדכון הדוח':!info.rule?'אין אומדן מאומת לשנה זו':!state.files.includes('combined')?'האומדן יוצג לאחר הפקת דוח מאוחד':
  'אומדן תיאורטי ליחיד, בהנחה שכל הקבלות שייכות למגיש אחד. הבסיס לחישוב הוא '+price(info.basis)+' לאחר איחוד כפילויות ובדיקת אישור למועד התרומה. אם בסיס החישוב השנתי עולה על '+price(info.rule[0])+', מחשבים 35% מהסכום כולו עד לתקרה של '+price(info.rule[1])+'. בפועל חלה גם מגבלה של 30% מההכנסה החייבת והזיכוי כפוף לחבות המס. אין הבטחה להחזר. לא נכללו יתרות משנים קודמות.'+
  (info.year>=2026?' משנת 2026 בדקו דיווח דיגיטלי באזור האישי של רשות המסים. האומדן כולל גם תרומות מאושרות שממתינות לבדיקה.':'')
 const intro='<div class="line intro"><div><b>שנת המס '+$('year').value+'</b><p>'+(state.updated?'עדכון דוח אחרון • '+new Date(state.updated).toLocaleString('he-IL'):state.scanned?'הסריקה הושלמה':'טרם בוצעה סריקה שנתית')+'</p></div>'+field('מקור התרומות','<select id="source"><option value="">כל המקורות יחד</option>'+options()+'</select>')+'</div>'

 const ready=!state.warning&&state.files.includes('combined')
 const stats=[['doc','קבלות ייחודיות',rows.length,'לאחר איחוד כפילויות'],['money','סך התרומות',price(total),'סכומים מספריים בלבד'],['check','מאושר לפי סעיף 46',price(approved),'אישור למועד התרומה'],['money','זיכוי מס תיאורטי',state.credit===null?'—':price(state.credit),!info.rule?'כללי השנה טרם אומתו':(source?'לכל משק הבית • ':'')+(ready&&info.year>=2026&&!info.historyError?'בסיס שאומת '+price(info.verified)+' • ':'')+'אין הבטחה להחזר']]
 const months='ינו פבר מרץ אפר מאי יונ יול אוג ספט אוק נוב דצמ'.split(' ')
 const bars=sums.map((v,i)=>'<div class="bar" title="'+price(v)+'" style="height:'+Math.max(0,85*v/Math.max(1,...sums))+'%"><b>'+(v?Math.round(v):'')+'</b><span>'+months[i]+'</span></div>').join('')
 return intro+'<div class="stats">'+stats.map(([i,t,v,s])=>'<div class="card stat"><div>'+t+'<span class="icon">'+icon(i)+'</span></div><strong>'+(ready?v:'—')+'</strong><small>'+s+'</small></div>').join('')+'</div>'+
 '<details class="credit"><summary title="'+note+'">איך מחושב הזיכוי?</summary>'+note+'</details><div class="grid"><section class="card"><div class="line"><h2>תרומות לפי חודש</h2><small>בשקלים • '+$('year').value+'</small></div><div class="chart">'+bars+'</div></section><section class="card quick"><h2>פעולות מהירות</h2>'+
 btn('goAutomatic','אוטומציה ועדכונים','automation')+ btn('start',state.accounts.length?'סריקת Gmail':'חיבור חשבון Gmail','scan',true)+btn('manual','העלאת קבלות ידנית','upload')+btn('inspect','מרכז בדיקה ('+(state.review.length+pendingCount())+')','review')+btn('combine','עדכון דוח מאוחד','report')+'</section></div>'+
 reportingPanel(rows,ready)+
 (state.rows.length?receiptList():card(state.scanned?'הסריקה הסתיימה ללא קבלות בשנה זו':'טרם נמצאו קבלות. התחילו בחיבור Gmail או בהעלאה ידנית.'))
}
function scan(){
 const connected=state.accounts.filter(a=>state.people[a].connected)
 const targets=connected
 if(!connected.length)return card('כדי לסרוק יש לחבר תיבה ולאמת אותה מול Google. '+btn('connect','חיבור חשבון Gmail','accounts',true))
 return '<div class="card form"><div class="tabs">'+btn('full','סריקה שנתית מלאה')+btn('delta','עדכון מצטבר')+'</div>'+
 field('תיבות לסריקה','<select id="account"><option value="*">'+(mode==='delta'?'כל התיבות המחוברות ('+connected.length+')':'כל התיבות יחד')+'</option>'+targets.map(a=>'<option value="'+esc(a)+'" '+(a===selected?'selected':'')+'>'+esc(accountLabel(a))+'</option>').join('')+'</select>')+
 (connected.length<state.accounts.length?'<p>תיבות ללא חיבור פעיל אינן נכללות. לחיבור עברו לחשבונות Gmail.</p>':'')+
 (mode==='delta'?'<small>כל תיבה ממשיכה מהעדכון שלה. בתיבה חדשה החיפוש מתחיל ב־1 בינואר השנה, ללא תלות בשנת המס המוצגת.</small>'+
 '<details id="advanced"><summary>הגדרות מתקדמות • הרחבת החיפוש לאחור</summary><p>בחרו תיבה אחת למעלה. אישור הסריקה ירחיב את הכיסוי של התיבה גם לעדכונים הבאים.</p>'+
 field('חיפוש היסטורי החל מתאריך','<input type="date" id="floor">')+'</details>':'<p>חיפוש הודעות שהתקבלו בשנת '+$('year').value+' ויצירת דוחות שנתיים.</p>')+
 '<small>הסריקה כוללת קבלות אפשריות, קליטה ידנית ועדכון הדוח המאוחד. הבדיקה המקדימה מקומית בלבד.</small>'+btn('plan','הצגת תכנית סריקה','review')+'<div id="preview" hidden class="hint"></div><div id="runBox" hidden>'+btn('run','אישור והפעלת סריקה','scan',true)+'</div></div>'
}
const personalMode='<a target="_blank" rel="noopener noreferrer" href="https://console.cloud.google.com/auth/overview/personal">Personal Mode</a>'
function gmailLink(id){
 const project=/^[a-z0-9-]{1,63}$/.test(id||'')?id:''
 return '<a target="_blank" rel="noopener noreferrer" href="https://console.cloud.google.com/apis/library/gmail.googleapis.com'+
  (project?'?project='+encodeURIComponent(project):'')+'">הפעלת Gmail API'+(project?' בפרויקט <bdi>'+esc(project)+'</bdi>':'')+'</a>'
}
function gmailSteps(){
 return '<p><strong>כל בעל תיבה מבצע את השלבים בחשבון שלו, עם פרויקט וקובץ נפרדים.</strong></p>'+
  '<ol class="guide"><li>בדקו את תמונת הפרופיל ב־Google. פתחו '+personalMode+' וצרו פרויקט אישי ב־Google Cloud. הפרויקט מנהל את הגישה לתיבה.</li>'+
  '<li>צרו לקוח OAuth מסוג <bdi>Desktop app</bdi>. לחצו Continue ואז Download JSON. הקובץ מכיל הגדרות חיבור פרטיות. אין לשתף אותו.</li>'+
  '<li>הזינו את הכתובת ובחרו את הקובץ למטה. פתחו <span id="projectLink">'+gmailLink()+'</span>, השוו את מזהה הפרויקט ולחצו Enable.</li>'+
  '<li>שמרו את החשבון ולחצו על ״אימות מול Google״ ליד הכתובת. אשרו קריאה בחשבון הזה בלבד.</li></ol>'
}
function mailboxCard(a){
 const p=state.people[a]
 return '<div class="account"><div class="line"><span>'+accountText(a)+'</span>'+
  '<span class="tag">'+(p.verified?'כתובת מאומתת • ':'')+esc(p.status)+'</span>'+
  btn('auth-'+a,'אימות מול Google','check',true)+'</div><small>'+gmailLink(p.project)+' • בעיית הרשאה? בדקו את החשבון דרך '+personalMode+'</small><div class="actions">'+
  field('שם לתצוגה','<input id="name-'+a+'" value="'+esc(p.name)+'" maxlength="60">')+
  btn('rename-'+a,'שמירה')+btn('disconnect-'+a,'ניתוק')+'</div></div>'
}
function workspaceEditor(primary){
 const w=state.workspace
 const choices=state.accounts.filter(a=>state.people[a].verified||a===primary)
 const pick='<select id="ownerMailbox"><option value="">ללא תיבה ראשית</option>'+
  choices.map(a=>'<option value="'+esc(a)+'" '+(a===primary?'selected':'')+'>'+esc(accountLabel(a))+'</option>').join('')+'</select>'
 return '<section id="workspaceOwner" class="card workspace">'+
  '<div class="ownerTitle"><span>'+icon('owner')+'</span><div><small>בעל המרחב • '+esc(w.name)+'</small><h2>'+esc(w.owner)+'</h2></div></div>'+
  '<div class="ownerMail"><strong>תיבת Gmail ראשית של בעל המרחב</strong>'+
  (primary?mailboxCard(primary):'<p>לא נבחרה תיבה ראשית. אפשר לנהל את המרחב גם בלי תיבת Gmail אישית.</p>')+'</div>'+
  '<details id="ownerSettings" '+(primary?'':'open')+'><summary>עריכת פרטי המרחב ובחירת תיבה ראשית</summary><div class="workspace">'+
  '<div class="two">'+field('שם המרחב','<input id="houseName" maxlength="48" value="'+esc(w.name)+'">')+
  field('שם בעל או בעלת המרחב','<input id="houseOwner" maxlength="48" value="'+esc(w.owner)+'">')+'</div>'+
  field('תיבה ראשית של בעל המרחב',pick)+
  '<small>בחרו רק תיבה של בעל המרחב שאומתה מול Google. הסימון מיועד לתצוגה בלבד ואינו מעניק גישה לדואר.</small>'+
  btn('saveHouse','שמירת פרטי המרחב','check',true)+'</div></details></section>'
}
const labelsRun={not_due:'המאגר עדכני',unavailable:'רענון המאגר נכשל',preview_required:'נדרש עדכון מצטבר ראשון',success:'הצלחה',success_with_pending:'הצלחה • נשארו פריטים לבדיקה',partial:'כשל חלקי',busy:'נדחה • המרחב בשימוש',failed:'כישלון',running:'הסריקה פועלת',interrupted:'הסריקה נקטעה',authentication_required:'נדרש אימות',retryable:'נדרש ניסיון נוסף'}
const metricLabels={
 messages_checked:'הודעות שנבדקו',new_messages:'הודעות חדשות',published:'קבלות חדשות',
 receipts_corrected:'קבלות שתוקנו',receipts_reused:'קבלות קיימות בשימוש חוזר',
 merged_copies:'עותקים שאוחדו במקור',manual_duplicates:'כפילויות שנמנעו בקליטה',
 manual_ingested:'קבצים שנקלטו',manual_review:'ידניות לבדיקה',added:'פוטנציאליים חדשים',
 open_candidates:'פוטנציאליים לבדיקה',pending:'הודעות שממתינות לקריאה',pending_messages:'הודעות להשלמה',
 pending_review:'מסמכים לבדיקה',pending_date:'תאריכים לבדיקה',pending_document:'מסמכים חסרים או שגויים',
 pending_year:'שנים לאישור',combined_review:'לבדיקה באיחוד',combined_pending:'מקורות להשלמה',
 combined_donations:'קבלות בדוח המאוחד',combined_copies:'כפילויות שנמנעו באיחוד',
 reports_checked:'דוחות שנבדקו',reports_updated:'דוחות שהשתנו',unchanged_reports:'דוחות ללא שינוי'
}
function activitySummary(run){
 const stages=run?.stages||[]
 if(!stages.length)return ''
 const years=[...new Set(stages.flatMap(x=>x.changed_years||[]))].sort()
 return '<h3>יומן פעילות</h3><p>'+(Number.isInteger(run.seconds)?'משך הריצה '+run.seconds+' שניות · ':'')+
  'שנות מס עם שינויים לפי השלבים שהושלמו · '+(years.join(', ')||'אין')+'</p>'+
  stages.map(x=>{
   const metrics=Object.entries(metricLabels).filter(([k])=>Number.isInteger(x[k])).map(([k,title])=>title+' '+x[k])
   const label=x.status==='running'&&run.status&&run.status!=='running'?'interrupted':x.status
   return '<section><b>'+esc(stageLabel(x.name,x.account))+'</b> · '+esc(labelsRun[label]||'ממתין')+
    (metrics.length?'<p>'+metrics.join(' · ')+'</p>':'')+'</section>'
  }).join('')
}
function stageLabel(name,account){
 if(name==='registry')return 'בדיקת מאגר העמותות'
 const slot=name.match(/^account_(\d+)_(primary|potential_(\d+))$/)
 if(slot)return (state?.people?.[account]?.name||'תיבה '+slot[1])+' · '+(slot[2]==='primary'?'סריקת Gmail לקבצים מצורפים':'חיפוש פוטנציאליים ב־Gmail '+slot[3])
 return name==='manual'?'קליטה ידנית':name.startsWith('combined_')?'איחוד דוחות קיימים לשנת '+name.slice(9)+' ללא סריקת Gmail':'עדכון'
}
function automation(){
 return '<div class="stack"><section class="card stack" id="dailyDelta" aria-live="polite"></section>'+
 card('<h2>מה נדרש להפעלה?</h2><p>התזמון כבוי בהתקנה חדשה. לאחר אימות כל תיבה הפעילו עדכון מצטבר ראשון ואשרו את טווח החיפוש. לכל תיבה נשמרת נקודת המשך נפרדת.</p><p>אפשר לסגור את הדפדפן ואת חלון היישום ולנעול את המסך. <b>יש להישאר מחוברים לחשבון Windows שהפעיל את התזמון.</b> כשהמחשב כבוי לא תתבצע סריקה. לאחר עדכון התזמון, המשימה בודקת בכניסה ובכל חצי שעה אם נדרשת השלמה. אין צורך להשאיר את היישום פתוח.</p>'+ '<p>לפני ההפעלה השלימו סריקה ראשונית לכל תיבה. אם נדרשת תצוגה מקדימה פתחו את סריקת Gmail ואשרו אותה שם.</p>'+btn('connect','ניהול חשבונות Gmail','accounts'))+'</div>'
}
let scheduleTimer
async function schedulePanel(mode='status',accounts=[]){
 const target=$('dailyDelta')
 if(!target)return
 clearTimeout(scheduleTimer)
 const time=$('dailyTime')?.value||'09:00'
 const expanded=$('dailyDetail')?.open
 target.textContent='בודק את מתזמן המשימות של Windows…'
 try{
  const s=await api('schedule',{mode,time,accounts,confirm:mode==='enable'})
  if(target!==$('dailyDelta'))return
  const people=s.accounts.map(a=>accountLabel(a)).join(' · ')||'טרם חוברו תיבות'
  const problems=Object.entries(s.run?.problems||{}).map(([id,code])=>code==='preview_required'?
   '<p role="alert">'+esc(state.people[id]?.name||id)+' · נדרש עדכון מצטבר ראשון במסך סריקת Gmail.</p>':
   '<p role="alert">'+esc(state.people[id]?.name||id)+' — '+(code==='mailbox_mismatch'?
    'נבחר חשבון שגוי. בחרו את כתובת התיבה הרשומה באימות מול Google.':
    'נדרש חיבור מחדש דרך חשבונות Gmail.')+' <button class="link" data-fix="'+esc(id)+'">מעבר לטיפול בתיבה</button></p>').join('')
  const stage=s.run?.stages||[],last=stage.at(-1)
  const outcome=s.running?'running':s.run?.status||(s.code?'failed':null)
  const details={taskName:'שם המשימה',executable:'קובץ הפעלה',app:'יישום',workspace:'מרחב פרטי',runtime:'נתוני פעילות',registry:'מאגר',receipts:'קבלות',reports:'דוחות',exports:'תיקי הגשה'}
  target.innerHTML='<div class="line"><h2>עדכון מצטבר יומי</h2><b class="tag">'+(s.running?'פעילה כעת':s.enabled?'מופעלת · '+esc(s.time):'כבויה')+'</b></div>'+
   (s.recovering?'<p class="hint">ניסיון התאוששות נוסף מתוכנן בבדיקה הבאה.</p>':'')+
   (s.missed?'<p class="hint" role="alert">הוחמצה הריצה היומית. המשימה תבדוק אם נדרשת השלמה בהפעלה הבאה.</p>':'')+
   (s.historyError?'<p role="alert">לא ניתן לאמת את יומן הריצות. בדקו את קובצי המרחב לפני ההשלמה.</p>':'')+
   (s.legacy?'<p role="alert">תזמון ישן · לחצו על עדכון השעה ואשרו כדי להוסיף בדיקות השלמה למשימה הקיימת.</p>':'')+
   '<p>מקור ההפעלה · מתזמן Windows'+(s.run?.slot?' · מועד מתוכנן <bdi>'+esc(s.run.slot.replace('T',' '))+'</bdi>':'')+
   '</p><p>מרחב · <bdi dir="ltr">'+esc(s.workspace||'—')+'</bdi></p>'+
   '<p>כל התיבות המחוברות · '+(s.accounts.map(accountText).join(' · ')||'טרם חוברו תיבות')+'</p><p>מיקום ההפעלה במחשב זה · <bdi dir="ltr">'+esc(s.app||'—')+'</bdi></p>'+
   (['failed','interrupted','partial','authentication_required','preview_required','busy'].includes(outcome)?'<p role="alert">'+esc(({authentication_required:'אמתו מחדש את התיבה במסך חשבונות Gmail.',preview_required:'הפעילו עדכון מצטבר ראשון במסך סריקת Gmail.',busy:'המתינו לסיום הפעולה הפעילה ואז רעננו.'})[outcome]||'בדקו את יומן ההפעלה, סגרו דוחות Excel פתוחים ובדקו את חיבור הרשת לפני עדכון מצטבר נוסף.')+'</p>':'')+
   '<div class="line"><span>הפעלה אחרונה <bdi>'+esc(s.last||'טרם הופעלה')+'</bdi></span><strong class="result '+(outcome==='success'?'good':outcome==='failed'?'bad':'')+'">'+esc(labelsRun[outcome]||(s.code===0?'הפעלה הסתיימה • אין פירוט':'אין תוצאה'))+'</strong><span>הפעלה הבאה <bdi>'+esc(s.next||'לא מתוכננת')+'</bdi></span></div>'+
   (s.running?'<p>מתבצע כעת · '+(last?esc(stageLabel(last.name,last.account)):'הכנה')+'</p>':'')+problems+activitySummary(s.run)+
   (s.accountError?'<p role="alert">בדקו את הגדרות התיבות. אפשר להשבית את התזמון גם ללא פרטי החשבונות.</p>':'')+
   (s.conflict?'<p role="alert">קיים תזמון אחר. השביתו אותו לפני ההפעלה כאן.</p>':'')+
   '<div class="actions"><label>שעה מקומית <input id="dailyTime" type="time" required value="'+esc(s.time)+'" '+(s.running?'data-blocked disabled':'')+'></label>'+
   '<button class="primary" id="enableDaily" '+(s.running||s.conflict||!s.accounts.length?'data-blocked disabled':'')+'>'+(s.enabled?'עדכון השעה':'הפעלת עדכון אוטומטי')+'</button>'+
   '<button id="disableDaily" '+(s.running||!s.enabled?'data-blocked disabled':'')+'>השבתה</button><button id="reloadDaily">רענון</button></div>'+
   '<details id="dailyDetail" '+(expanded?'open':'')+'><summary>פרטים מתקדמים ויומן הפעלה מסונן</summary><dl>'+Object.entries(details).map(([k,title])=>'<dt>'+title+'</dt><dd dir="ltr">'+esc(s[k]||'—')+'</dd>').join('')+'</dl>'+
   '<h3>הפעלה אחרונה · קוד בדיקת Windows האחרונה '+esc(s.code??'—')+'</h3><ol>'+stage.map((x,i)=>'<li>'+esc(x.name)+' · '+esc((x.status==='running'&&!s.running?labelsRun.interrupted:labelsRun[x.status])||(i===stage.length-1&&s.running?'בביצוע':'התחיל'))+(x.started?' · <bdi>'+esc(x.started.slice(11,19))+'</bdi>':'')+'</li>').join('')+'</ol><pre>'+esc(JSON.stringify(stage,null,2))+'</pre>'+(stage.length?'':'אין שלבים שמורים')+'</details>'
  for(const link of target.querySelectorAll('[data-fix]'))link.onclick=()=>{
   go('accounts')
   const button=$('auth-'+link.dataset.fix)
   button?.scrollIntoView({block:'center'})
   button?.focus()
  }
  if(s.checking)for(const id of ['enableDaily','disableDaily','dailyTime'])$(id).setAttribute('data-blocked','')
  lock(busy)
  click('enableDaily',()=>{
   const input=$('dailyTime')
   if(!input.reportValidity())return
   if(confirm('להפעיל עדכון מצטבר מדי יום בשעה '+input.value+' לכל התיבות המחוברות, כולל כל תיבה שתאושר בעתיד? אם השעה עברה, תיתכן השלמה כבר בבדיקה הקרובה.\n'+people))return schedulePanel('enable',s.accounts)
  })
  click('disableDaily',()=>confirm('להשבית את העדכון האוטומטי?')&&schedulePanel('disable'))
  click('reloadDaily',()=>schedulePanel())
  if(s.running||s.checking)scheduleTimer=setTimeout(()=>{if($('dailyDelta')===target)schedulePanel()},8000)
 }catch(e){target.textContent=e.message}
}

function findingCell(r){
 if(state.creditInfo.year<2026)return '—'
 const f=r.finding
 const number=r.digital==='indicator'?'זוהה מספר דיווח':r.digital==='missing'?'לא זוהה מספר':'מספר חריג או חוזר'
 const evidence='<small>'+number+' <bdi>'+esc(r.tax)+'</bdi></small>'
 if(!f||state.warning||state.creditInfo.historyError)return evidence
 const status=f.verified?'אומת באזור האישי':'נדרש אימות'
 return '<div class="finding">'+evidence+'<details><summary>'+status+'</summary>'+
 (f.changed?'<p>פרטי הקבלה השתנו. בדקו שוב.</p>':'')+
 '<p>השוו את פרטי התרומה ל<a target="_blank" rel="noopener" href="https://www.gov.il/he/service/personal_area_taxes">אזור האישי של רשות המסים</a>.</p>'+
 '<label>דיווח דיגיטלי<select class="portal"><option value="pending">נדרש אימות</option><option value="verified" '+(f.verified?'selected':'')+'>אומת באזור האישי</option></select></label>'+
 '<button data-finding="'+esc(r.id)+'">שמירה</button>'+(f.recorded?'<small>תועד ב־'+esc(new Date(f.recorded).toLocaleDateString('he-IL'))+'</small>':'')+'</details></div>'
}
function matchesFinding(r){
 const k=$('digitalFilter')?.value
 if(!k)return true
 if(k==='number')return r.digital==='indicator'
 if(!r.finding||state.warning||state.creditInfo.historyError)return false
 return k==='confirmed'?r.finding.verified:!r.finding.verified
}
function reportingPanel(rows,ready){
 if(state.creditInfo.year<2026)return ''
 const eligible=rows.filter(r=>r.eligible)
 if(state.warning)return ''
 if(state.creditInfo.historyError)return card('<p role="alert">לא ניתן לקרוא את היסטוריית הבדיקות. בדקו את הרשאות התיקייה ושחזרו מגיבוי אם קיים. הנתונים המקוריים נשמרו.</p>')
 const sum=ok=>ready?price(source?eligible.filter(r=>r.finding.verified===ok).reduce((s,r)=>s+r.money,0):state.creditInfo[ok?'verified':'pending']):'—'
 return card('<h2>דיווח דיגיטלי</h2><p>הסכומים כוללים רק תרומות שאושרו לפי סעיף 46. רשימת הבדיקה כוללת את כל הקבלות במקור שנבחר.</p><div class="line"><span>אומת באזור האישי <b id="verifiedSum">'+sum(true)+'</b></span><span>נדרש אימות <b id="pendingSum">'+sum(false)+'</b></span></div>'+
 '<p>מספר בקבלה אינו מוכיח שהתרומה שויכה אליכם. אם לא זוהה מספר, ייתכן שהתרומה דווחה. בדקו באזור האישי של רשות המסים ושמרו את מצב האימות בשורת הקבלה. תיבת המקור אינה מעידה על זהות התורם. אין חיבור אוטומטי לאזור האישי.</p>'+
 btn('attention','בדיקת תרומות שדורשות טיפול ('+rows.filter(r=>!r.finding.verified).length+')','review'))
}

function registryPanel(){
 const r=state.registry||{}
 const sources={official_download:'משרד המשפטים • CSV',official_api:'משרד המשפטים • API',manual_csv:'CSV בייבוא ידני',local:'עותק מקומי'}
 const stamp=r.updated?new Date(r.updated).toLocaleString('he-IL'):'טרם בוצע'
 return card('<div class="line"><h2>מאגר עמותות</h2><span class="tag">'+(r.count?'זמין במחשב':'טרם נטען')+'</span></div>'+
  '<p>עמותות במאגר • <strong>'+Number(r.count||0).toLocaleString('he-IL')+'</strong> | מקור • '+esc(sources[r.source]||'—')+
  ' | עדכון מוצלח אחרון • <bdi>'+esc(stamp)+'</bdi></p>'+
  (r.count?'<small>נקראו '+Number(r.count+(r.quarantined||0)).toLocaleString('he-IL')+' רשומות • אומתו '+Number(r.count).toLocaleString('he-IL')+' • בהסגר '+esc(r.quarantined||0)+'</small>':'')+
  (r.error?'<p role="alert" class="error">'+esc(r.error)+(r.count?' המאגר המקומי זמין לשימוש.':'')+'</p>':'')+
  '<p>המאגר משמש לזיהוי שמות בלבד. הרישום אינו אישור לפי סעיף 46. באוטומציה היומית ייבדק הצורך ברענון לאחר שבעה ימים.</p>'+
  '<div class="actions">'+btn('registry','עדכון מאגר','down',!r.count)+'</div>'+
  '<details><summary>ייבוא ידני מקובץ CSV</summary><p>הורידו את קובץ העמותות הרשומות המלא מ'+
  '<a href="https://data.gov.il/he/datasets/ministry_of_justice/moj-amutot/be5b7935-3922-45d4-9638-08871b17ec95" target="_blank" rel="noopener noreferrer">אתר משרד המשפטים</a>. בחרו את הקובץ המקורי ללא עריכה. התוכן נבדק במחשב, אך מקור הקובץ הידני אינו ניתן לאימות ללא חיבור.</p>'+
  field('קובץ עמותות עד 100 מגה בייט','<input id="registryFile" type="file" accept=".csv">')+
  btn('registryImport','בדיקה וייבוא CSV','upload')+'</details>')
}
function accounts(){
 const primary=state.accounts.find(a=>a===state.workspace.primaryAccount)
 const rest=state.accounts.filter(a=>a!==primary)
 const linked=rest.filter(a=>state.people[a].connected)
 const pending=rest.filter(a=>!state.people[a].connected)
 return '<div class="stack">'+(!state.accounts.length?card('<h2>2 מתוך 2 • חיבור תיבה לבחירה</h2><p>אפשר לערוך את פרטי המרחב כעת או בהמשך.</p><div class="actions">'+btn('toGmail','חיבור Gmail','accounts',true)+btn('skipGmail','המשך ללא Gmail')+'</div>'):'')+workspaceEditor(primary)+btn('goAutomatic','אוטומציה ועדכונים','automation')+
  '<section class="card stack" id="additionalMail"><div class="line"><h2>'+
  (primary?'תיבות Gmail מורשות נוספות':'תיבות Gmail מורשות במרחב')+'</h2><span class="tag">'+linked.length+'</span></div>'+
  '<small>כל תיבה מחוברת באישור נפרד של בעליה. הקבלות מכל התיבות ומהעלאות ידניות נכללות בדוח הביתי המשותף.</small>'+
  (linked.map(mailboxCard).join('')||'<p>אין כרגע תיבות נוספות מחוברות.</p>')+'</section>'+
  (pending.length?'<section class="card stack" id="pendingMail"><h2>תיבות שממתינות לחיבור או לאימות</h2>'+pending.map(mailboxCard).join('')+'</section>':'')+
 '<form id="add" class="card form" autocomplete="off"><h2>הוספת חשבון</h2>'+gmailSteps()+'<div class="two">'+field('כתובת Gmail של התיבה','<input required id="email" dir="ltr" type="email">')+'</div>'+field('קובץ JSON שהורדתם מ־Google','<input type="file" accept=".json" required id="json">')+'<small>הקובץ והאסימון נשמרים במחשב זה בלבד. הרשאה לקריאת Gmail בלבד. האימות בודק את הכתובת ומבצע חיפוש מוגבל ליום האחרון ללא הורדת תוכן.</small>'+btn('save','שמירת חשבון','accounts',true)+'</form>'+registryPanel()+'</div>'
}
function review(){
 const manual=tab==='review', reasons={review_publication_pending:'טיפול ממתין לפרסום',candidate_duplicate_review:'חשד לכפילות',historical_duplicate_candidate:'חשד לכפילות עם קבלה קודמת',deferred_tax_year:'שנת מס אחרת',invalid_donation_amount:'סכום לא תקין',invalid_donation_date:'תאריך לא תקין',document_source_unavailable:'קובץ מקור חסר',review_required:'נדרשת בדיקה',source_report_missing:'דוח מקור חסר',unsupported_document:'מסמך לא מזוהה',organization_review:'נדרש זיהוי עמותה',ambiguous_receipt_identity:'מספר קבלה לא חד־משמעי',missing_or_ambiguous_date_or_amount:'תאריך או סכום חסר',ambiguous_donation_amount:'סכום לא חד־משמעי',duplicate_manual_receipt:'חשד לכפילות',unverified_source_or_date:'מקור או תאריך שלא אומתו'}
 return reviewBody({...reasons,possible_duplicate:'חשד לכפילות — בדקו את הדוחות והמקורות במסך הדוחות',ambiguous_cross_source_match:'נמצאה התאמה לא ודאית בין מקורות',unverified_donation_date:'תאריך התרומה לא אומת במסמך',manual_amount_review:'בדקו את הסכום מול הקבלה'})
}
function historyPanel(){
 return card('<div class="line"><h2>היסטוריית הגשות</h2><span class="tag">כל שנות המס</span></div>'+
  '<small>הסכומים מתייחסים לקבלות שנבחרו בכל יצוא. הכנת תיק אינה שולחת אותו לרשות המסים.</small>'+
  '<div id="exportHistory" aria-live="polite">טוען תיקים…</div>')
}
async function showHistory(){
 const panel=$('exportHistory')
 if(!panel)return
 try{
  const records=await api('export-history')
  if(!panel.isConnected)return
  panel.innerHTML=table(['שנת מס','מועד היצוא','קבלות להגשה','סכום מוכר שנבחר','תיקייה'],records.map((r,i)=>{
   const [date,time]=r.created.split('T')
   return [r.year,identifierText(date.split('-').reverse().join('/')+' '+time),r.count??'לא זמין',r.total==null?'לא זמין':price(r.total),btn('historyOpen'+i,'פתיחת התיקייה','report')]
  }),'עדיין אין תיקי הגשה בתיקייה זו')
  records.forEach((r,i)=>click('historyOpen'+i,()=>api('folder',{kind:'package',name:r.name})))
 }catch{panel.textContent='לא ניתן להציג את ההיסטוריה כרגע. נסו לרענן את הדף.'}
}

function comparePair(account,pair){
 const dialog=document.createElement('dialog')
 dialog.dataset.comparison=''
 dialog.innerHTML='<div class="stack"><h2>בדיקת כפילות</h2>'+
  '<p>תאריך וסכום זהים אינם הוכחה לכפילות. השוו את שני המסמכים. אם אין ודאות השאירו לבדיקה.</p>'+
  pair.rows.map((row,i)=>'<button type="button" data-source="'+i+'">PDF • '+esc(row.join(' • '))+(pair.verified&&!i?' • יישאר בדוח':'')+'</button>').join('')+
  '<form method="dialog"><button value="">להשאיר לבדיקה</button> '+
  (pair.verified ? '<button disabled value="archive">המשך לאישור ארכיון</button>' :
   pair.number ? '<button disabled value="fill">מילוי מספר קבלה בשתי השורות • '+esc(pair.number)+'</button>' :
  '<button disabled value="distinct">שתי תרומות נפרדות</button> '+
  '<button disabled value="duplicate">אותה תרומה</button>')+'</form></div>'
 const seen=new Set()
 for(const button of dialog.querySelectorAll('[data-source]'))button.onclick=guard(async()=>{
  const i=button.dataset.source
  await openPdf({account,sha:pair.hashes[i]})
  seen.add(i)
  if(seen.size===2)for(const choice of dialog.querySelectorAll('form button'))choice.disabled=false
 })
 document.body.append(dialog)
 return new Promise(resolve=>{
  dialog.onclose=()=>{dialog.remove();resolve(dialog.returnValue)}
  dialog.showModal()
 })
}

async function previewDuplicates(account,focus,afterSave=false){
 const year=+$('year').value
 lock(true)
 try{
  const request={account,year,focus}
  let plan=await api('duplicate-preview',request)
  if(!plan.removed){
   for(const pair of plan.candidates||[]){
    const decision=await comparePair(account,pair)
    if(!decision)continue
    if(decision==='fill' && !confirm('אימתתם בשני מסמכי המקור את מספר הקבלה '+pair.number+'?'))return
    Object.assign(request,{candidate:pair.token,decision})
    plan=await api('duplicate-preview',request)
    break
   }
   if(!request.decision&&focus)return afterSave?undefined:message('אין זוג מאומת לאיחוד. השורות נשמרו לבדיקה.')
   if(!request.decision)return message('לא בוצע תיקון. עדיין ייתכנו כפילויות לבדיקה.')
  }
  if(focus&&plan.removed&&!request.decision){
   const pair=plan.comparisons?.[0]
   if(!pair)return message('אין תצוגה מאומתת של שני המקורות. לא בוצע איחוד.',true)
   if(await comparePair(account,{...pair,verified:true})!=='archive')return
  }
  const moves=plan.archive_to_survivor.map(([from,to],i)=>from.join(' ')+' ← '+to.join(' ')+' • '+plan.amounts[i]+' ₪').join('\n')
  const details=request.decision==='fill'?'למלא את המספר בשתי השורות ולעדכן את הדוח המאוחד ללא איחוד? האיחוד ידרוש אישור נפרד.':
   request.decision==='distinct'?'לאשר שמדובר בשתי תרומות נפרדות? שתי השורות יישמרו.':
   ['מספר שורות שיועברו לארכיון: '+plan.removed,moves,
    'קובצי המקור יישמרו והדוח המאוחד יעודכן. לאשר את התיקון?'].join('\n')
  if(!confirm([accountLabel(account),year,details].join('\n')))return
  const result=await api('duplicate-approve',{...request,approval:plan.approval})
  await refresh()
  if(request.decision==='fill'){
   message('שני המספרים נשמרו. האיחוד דורש אישור נפרד.')
   if(focus)return await previewDuplicates(account,focus,true)
   return
  }
  message('שורות שהועברו לארכיון: '+result.removed+' • גיבוי: '+result.snapshot)
 }finally{lock(false)}
}
async function historicalReview(){
 let groups
 lock(true)
 try{groups=await api('history-preview')}finally{lock(false)}
 const labels={...qualityLabels,active:'קבלות פעילות',missing:'מספר חסר',recoverable:'ניתן להשלמה',ambiguous:'מספרים סותרים',
  cross_account_review:'התאמה אפשרית בחשבון אחר',inconsistent:'אין אימות מלא',protected:'ערך מוגן',unresolved:'נדרשת בדיקה ידנית',missing_source:'מקור לא מאומת',
  organization_review:'לבדיקת עמותה',missing_registration:'מספר עמותה חסר',invalid_registration:'מספר עמותה לא תקין',
  unlisted:'לא נמצא במאגר',registry_unavailable:'מאגר לא זמין',missing_name:'שם חסר',name_mismatch:'שם שונה מהמאגר',
  identity_conflict:'אי התאמה למקור',pdf_registration:'מספר במסמך',issuer_unverified:'העמותה לא אומתה במסמך',issuer_proposal:'הצעת תיקון עמותה',
  section46_review:'סעיף 46 ללא אישור מוצג',incomplete:'הבדיקה לא הושלמה'}
 const dialog=document.createElement('dialog')
 dialog.innerHTML='<h2>השלמת מספרי קבלה חסרים</h2><p>הסעיפים חופפים. כל קבלה נספרת פעם אחת לתיקון בחשבון המקור. סעיף 46 מוצג בנפרד ואינו מעיד על תקלה. בחרו חשבון ושנה לבדיקת המקורות.</p>'+
  btn('closeHistoryReview','סגירה')+table(['שנה','חשבון','תוצאות','פרטים'],groups.map((g,i)=>[
   g.year,display(g.account),Object.entries(g.counts).map(([k,v])=>esc(labels[k]||k)+' '+v).join(' · '),
   btn('showHistory'+i,'הצגה')]),'אין דוחות')+'<div id="historyDetails"></div>'
 document.body.append(dialog)
 dialog.onclose=()=>dialog.remove()
 dialog.showModal()
 click('closeHistoryReview',()=>dialog.close())
 function show({year,account,rows}){
  const area=$('historyDetails')
  area.innerHTML='<h3>'+display(account)+' • '+year+'</h3>'+table(['בחירה','שורה','עמותה','תאריך','סכום','הצעה','בדיקה','מקור'],
   rows.map((r,i)=>[r.token?'<input type="checkbox" aria-label="בחירת שורה '+r.row+'" value="'+esc(r.token)+'">':'',
    esc(r.sheet)+' '+r.row,esc(r.org),identifierText(r.date),esc(r.amount),identifierText(r.number),
    [r.reason,r.detail,r.identifier_conflict&&'identifier_conflict',r.duplicate&&'duplicate_rows',...r.issues].filter(Boolean).map(k=>esc(labels[k]||k)).join(' · ')+(r.review_issuer?btn('orgHistory'+i,'בדיקת עמותה '+esc(r.issuer||'')):''),
    r.sha?btn('pdfHistory'+i,'PDF'):'']),'אין פריטים לבדיקה')+
   '<p>ההשלמה אינה מאחדת תרומות. לאחר השמירה יש לבדוק כפילויות בנפרד.</p>'+(rows.some(r=>r.token)?btn('applyHistory','אישור השלמת המספרים שנבחרו'):'')
  rows.forEach(({sha,issuer},i)=>{
   click('pdfHistory'+i,()=>openPdf({account,year,sha}))
   click('orgHistory'+i,()=>{dialog.close();return issuerDialog({account,year,sha,issuer})})
  })
  click('applyHistory',async()=>{
   const tokens=Array.from(area.querySelectorAll('input:checked'),e=>e.value)
   if(!tokens.length||!confirm('להשלים מספרי קבלה שנבדקו? כמות: '+tokens.length))return
   dialog.close()
   let result
   lock(true)
   try{result=await api('history-fill',{account,year,tokens})}finally{lock(false)}
   await refresh()
   message('הושלמו '+tokens.length+' מספרי קבלה. גיבוי: '+result.snapshot)
  })
  area.scrollIntoView()
 }
 groups.forEach((g,i)=>click('showHistory'+i,()=>show(g)))
 const current=groups.find(g=>g.year===+$('year').value&&g.rows.length)
 if(current)show(current)
}
function reports(){
 return card(btn('historicalReview','השלמת מספרי קבלה חסרים','report'))+card(Object.entries(state.locations).map(([k,v])=>'<div class="line"><bdi>'+esc(v)+'</bdi>'+btn('open'+k,k==='receipts'?'פתיחת תיקיית הקבלות':k==='reports'?'פתיחת תיקיית הדוחות':'פתיחת תיקיית ההגשות','report')+'</div>').join(''))+card('<h2>דוחות לשנת '+$('year').value+'</h2><small>הקבצים כוללים מידע אישי. שמרו אותם בתיקייה פרטית. קישורים מקומיים עשויים לדרוש את מיקום הדוח המקורי.</small>'+ (state.files.map(a=>'<div class="line"><b>'+(a==='combined'?'דוח מאוחד • '+esc(state.workspace.name):display(a))+'</b><small>נשמר ב־<bdi>'+esc(state.fileDates[a])+'</bdi><span class="oldFile" hidden> • עותק שמור לפני סיום העדכון</span></small>'+(state.accounts.includes(a)?btn('duplicates-'+a,'בדיקת כפילויות','report'):'')+btn('file-'+a,'הורדת Excel','down')+'</div>').join('')||'טרם הופקו דוחות לשנה זו')+btn('combine','עדכון דוח מאוחד','report',true))+historyPanel()
}
function render(){
 const info=state.installation
 if(info)$('installation').innerHTML='<summary>פרטי התקנה • <bdi>'+esc(info.version)+'</bdi> • פורט '+esc(info.port)+'</summary>'+
  '<p>תיקיית היישום <bdi>'+esc(info.app)+'</bdi></p><p>תיקיית נתונים פעילה <bdi>'+esc(info.data||'טרם נבחרה')+'</bdi></p>'
 token=null
 if(state.registryFailure){
  $('household').hidden=true
  document.querySelector('header .actions').hidden=true
  $('nav').innerHTML=''
  $('title').textContent='מאגר העמותות אינו זמין'
  $('subtitle').textContent='הצגת הדוחות מושהית עד לבדיקת הקבצים'
  $('content').innerHTML=card('<p role="alert">'+esc(state.registryFailure)+'</p>'+btn('retryRegistry','בדיקה חוזרת','check',true))
  click('retryRegistry',refresh)
  return
 }
 $('household').hidden=!!state.setup
 if(!state.setup)$('household').textContent='מרחב ביתי • '+state.workspace.name+'  |  בעל המרחב • '+state.workspace.owner
 document.querySelector('header .actions').hidden=!!state.setup
 if(state.setup){
  $('nav').innerHTML='<button id="n-guide" aria-current="page" class="active">'+icon('guide')+labels.guide+'</button>'
  $('title').textContent=labels.guide
  $('subtitle').textContent='נבחר תיקייה פרטית ונחבר את חשבון הדואר'
  $('content').innerHTML=gettingStarted()
  click('n-guide',()=>window.scrollTo(0,0))
  click('useDefault',()=>{$('location').value=state.suggested})
  click('chooseLocation',async()=>{
   lock(true)
   try{
    await api('configure',{path:$('location').value})
    page='accounts'
    await refresh()
    message('התיקייה נוצרה. כעת אפשר לחבר את התיבה במסך ״חשבונות Gmail״')
   }finally{lock(false)}
  })
  return
 }
 $('storageWarning').hidden=!state.storageWarning
 $('nav').innerHTML=Object.entries(labels).map(([id,t])=>'<button id="n-'+id+'" class="'+(page===id?'active':'')+'">'+icon(id)+t+(id==='review'?'<b>'+(state.review.length+pendingCount())+'</b>':'')+'</button>').join('')
 $('n-'+page).setAttribute('aria-current','page')
 Object.keys(labels).forEach(id=>click('n-'+id,()=>go(id)))
 $('title').textContent=labels[page];$('subtitle').textContent=desc[page]
 $('export').hidden=!state.files.includes('combined')
 $('content').innerHTML=({home,automation,guide:gettingStarted,submit:submitPage,scan,review,report:reports,accounts,upload:()=>'<div class="card form"><h2>הוספת קובצי PDF</h2><p>העלאה ידנית משלימה את הסריקה ב־Gmail ומאפשרת להוסיף גם קבלות מאתר, מ־WhatsApp או מהמחשב.</p><p>מצאתם קבלה ב״הודעות לטיפול״? פתחו את ההודעה המקורית ב־Gmail, בדקו שזו קבלה על תרומה והורידו את ה־PDF. העלו אותו כאן. רק לאחר שווידאתם שהקבלה נקלטה בדוח המאוחד, חזרו ל״מרכז בדיקה״, בחרו ״נקלט״ ולחצו על ״שמירה״.</p><p> עד 30 מגה בייט יחד. כל השנים הרלוונטיות יעודכנו. זיהוי סעיף 46 עשוי לשלוח מספר עמותה לרשות המסים.</p><label>שם התורם לכל הקבצים בבחירה (לא חובה)<input id="donor" maxlength="80" placeholder="לא ידוע"></label><small>השם נשמר כהערה פרטית בלבד. לתורמים שונים העלו כל קבוצה בנפרד. אין להסיק את שם התורם מכתובת הדואר.</small><input type="file" id="pdf" aria-label="בחירת קובצי קבלות" accept=".pdf" multiple>'+btn('import','קליטה ועדכון הדוח המאוחד','upload',true)+'</div>'})[page]()
 if(!state.registry?.count&&['accounts','home','scan','guide'].includes(page)){
  $('content').insertAdjacentHTML('afterbegin',card('<h2>מאגר העמותות עדיין לא נטען</h2><p>בחשבונות Gmail פתחו את מאגר העמותות ולחצו על ״עדכון מאגר״. אפשר לעדכן לפני חיבור התיבה. המאגר נשמר במחשב ומתעדכן אחת לשבוע כשהאוטומציה פועלת.</p>'+btn('openRegistry','מעבר לעדכון מאגר העמותות','down',true)))
  click('openRegistry',()=>{if(page!=='accounts')go('accounts');$('registry').scrollIntoView({block:'center'});$('registry').focus()})
 }
 bindTools()
 if(page==='automation')schedulePanel()
 click('start',()=>go(state.accounts.length?'scan':'accounts'));click('manual',()=>go('upload'));click('inspect',()=>go('review'));click('reports',()=>go('report'))
 click('historicalReview',historicalReview)
 state.accounts.forEach(a=>click('duplicates-'+a,()=>previewDuplicates(a)))
 click('combine',()=>begin('combined'));click('registry',()=>begin('registry'))
 click('registryImport',()=>{
  const file=$('registryFile').files[0]
  if(!file||!file.name.toLowerCase().endsWith('.csv')||!file.size||file.size>100*1024*1024)
   throw Error('בחרו קובץ CSV מלא עד 100 מגה בייט')
  return begin('registry-csv',file)
 })
 for(const a of state.files)click('file-'+a,()=>download(a))
 for(const a of state.accounts)click('auth-'+a,()=>begin('verify',{account:a}))
 if(page==='review'){
  for(const b of document.querySelectorAll('[data-filter]'))b.onclick=()=>{reviewSource=b.dataset.filter;render()}
  click('historyTab',()=>{tab='history';render()})
  $(tab==='review'?'reviewTab':tab==='history'?'historyTab':'potTab').className='chosen'
  click('reviewTab',()=>{tab='review';render()});click('potTab',()=>{tab='potential';render()})
 }
 if($('account')){
  $(mode).className='chosen'
  for(const m of ['full','delta'])click(m,()=>{mode=m;selected='*';render()})
  const reset=()=>{selected=$('account').value;token=null;$('runBox').hidden=$('preview').hidden=true}
  $('account').onchange=()=>{if($('floor'))$('floor').value='';reset()}
  if($('floor')){
   $('floor').oninput=reset
   $('advanced').ontoggle=()=>{if(!$('advanced').open){$('floor').value='';reset()}}
  }
  click('plan',async()=>{
   reset();message();lock(true)
   try{
    const floor=$('advanced')?.open?$('floor').value:''
    if(floor&&selected==='*')throw Error('לחיפוש היסטורי בחרו תיבה אחת')
    const r=await api('plan',{account:selected,mode,floor,backfill:!!floor})
    token=r.token;$('preview').textContent=r.text+' מספר ההודעות החדשות אינו ידוע עד להפעלה. התכנית תקפה לחמש דקות.'
    $('preview').hidden=$('runBox').hidden=false
   }finally{lock(false)}
  })
  click('run',()=>begin('execute',{token}))
 }
 click('saveHouse',async()=>{
  await api('workspace',{name:$('houseName').value,owner:$('houseOwner').value,primaryAccount:$('ownerMailbox').value})
  await refresh();message('פרטי המרחב נשמרו')
 })
 click('toGmail',()=>$('add').scrollIntoView())
 click('skipGmail',()=>go('home'))
 if($('json'))$('json').onchange=guard(async e=>{
  const input=e.target,file=input.files[0]
  $('projectLink').innerHTML=gmailLink()
  if(!file)return
  if(file.size>64000)throw Error('קובץ הגדרות גדול מדי')
  let id
  try{id=JSON.parse(await file.text())?.installed?.project_id}catch{}
  if(input.files[0]!==file)return
  if(typeof id!=='string'||!/^[a-z0-9-]{1,63}$/.test(id))throw Error('הורידו קובץ JSON מקורי של לקוח Desktop דרך Personal Mode')
  $('projectLink').innerHTML=gmailLink(id)
  message()
 })
 if($('add'))$('add').onsubmit=guard(async e=>{
  e.preventDefault()
  const file=$('json').files[0]
  if(file.size>64000)throw Error('קובץ הגדרות גדול מדי')
  let credentials
  try{credentials=JSON.parse(await file.text())}catch{throw Error('קובץ JSON אינו תקין')}
  const address=$('email').value.trim().toLowerCase()
  const replace=state.accounts.find(a=>state.people[a].address.toLowerCase()===address)
  if(replace&&!confirm('להחליף את קובץ החיבור עבור הכתובת הקיימת? הדוחות יישמרו.'))return
  await api('add',{address,replace,account:'box'+crypto.randomUUID().slice(0,8),credentials})
  await refresh()
  const saved=state.accounts.find(a=>state.people[a].address.toLowerCase()===address)
  $('auth-'+saved)?.focus()
  message('החשבון נשמר. כעת לחצו על אימות מול Google')
 })
 click('import',async()=>{
  const files=[...$('pdf').files]
  if(files.reduce((n,f)=>n+f.size,0)>30000000)throw Error('חריגה ממגבלת 30 מגה בייט')
  if(!files.length)throw Error('בחרו לפחות קובץ אחד')
  const pdfs=await Promise.all(files.map(f=>new Promise((ok,fail)=>{const r=new FileReader();r.onload=()=>ok(r.result.split(',')[1]);r.onerror=fail;r.readAsDataURL(f)})))
  await begin('manual',{pdfs,donor:$('donor').value})
 })
 lock(busy)
}
let reconnectMessage="",running=false,automatic=false,seenJob='',pollSeq=0
function lock(v){
 busy=v
 for(const marker of document.querySelectorAll('.oldFile'))marker.hidden=!running
 const reads='#nav button,#refresh,#year,#results,#source,#query,#digitalFilter,#attention,#goAutomatic,#reloadDaily,#sort,#approval,#account,#full,#delta,#reviewTab,#potTab,#historyTab,[data-filter],[data-pdf],[id^="file-"],#start,#manual,#inspect,#reports,#backHome,#connect,#export'
 for(const el of document.querySelectorAll('button,input,select')){
  // Background status polling must leave PDF gating and cancellation to comparePair.
  if(el.closest('dialog[data-comparison]'))continue
  el.disabled=el.hasAttribute('data-blocked')||(v&&!el.matches('#nav button'))||(viewLoad&&!el.matches('#nav button,#year'))||(running&&!el.matches(reads))
 }
}

let displayedYear,viewLoad
function refresh(onFocus=false){
 updateYears()
 const year=$('year').value
 if(onFocus===true&&viewLoad?.year===year)return viewLoad.promise
 const request={year,promise:null}
 viewLoad=request
 if(displayedYear&&year!==displayedYear)$('content').hidden=true
 lock(busy)
 request.promise=refreshView(request,onFocus===true)
 return request.promise
}
async function refreshView(request,reuse){
 const {year}=request
 const current=()=>viewLoad===request&&$('year').value===year
 try{
  const fresh=await api('view',{year:+year})
  if(!current())return
  const sameReport=displayedYear===year&&fresh.revision&&fresh.revision===state?.revision
  const filters=page==='home'&&displayedYear===year
    ?['query','approval','digitalFilter','sort','issue'].map(id=>[id,$(id)?.value]):[]
  if(!fresh.registryFailure&&(!state||state.registryFailure))page=fresh.setup?'guide':(!fresh.accounts.length&&!fresh.files.length?'accounts':'home')
  fresh.reuseQuality=reuse||!sameReport||!!qualityWork
  if(sameReport&&fresh.publicationTrusted&&!fresh.publicationPending){
   fresh.qualityWarning=state.qualityWarning
   if(reuse&&Date.now()-state.qualityAt<30000){
    const previous=new Map(state.rows.map(r=>[r.id,r.issues]))
    for(const row of fresh.rows)row.issues=previous.get(row.id)
    fresh.qualityChecked=true
    fresh.qualityAt=state.qualityAt
   }
  }
  if(!$('message').textContent||$('message').textContent===state?.warning)message(fresh.warning||'',!!fresh.warning)
  state=fresh;displayedYear=year;render()
  if($('receipts')){
   for(const [id,value] of filters)if($(id)&&value!==undefined)$(id).value=value
   draw()
  }
 }catch(e){
  if(!current())return
  if(displayedYear)$('year').value=displayedYear
  throw e
 }finally{
  if(viewLoad===request){
   viewLoad=null
   $('content').hidden=false
   lock(busy)
   loadQuality()
  }
 }
}
async function begin(action,data){
 lock(true);message()
 try{
  await api(action,data)
  running=true
  if(['verify','registry','registry-csv'].includes(action))window.scrollTo(0,0)
 }finally{lock(false)}
 await poll()
}
async function poll(){
 clearTimeout(timer)
 const serial=++pollSeq
 try{
  const r=await api('status')
  if(serial!==pollSeq)return
  if(reconnectMessage&&$('message').textContent===reconnectMessage)message()
  reconnectMessage=''
  const wasAutomatic=automatic
  automatic=!!r.automatic
  const wasRunning=running, changed=r.run!==seenJob
  running=r.busy
  $('activity').hidden=!running&&!r.log.length&&!r.stages?.length
  $('activitySummary').innerHTML=activitySummary(r)
  if(r.automatic){
   const step=r.stages?.at(-1)
   r.stage='עדכון אוטומטי · '+(step?stageLabel(step.name,step.account):'הכנה')
   if(!wasRunning&&page==='automation')schedulePanel()
  }
  document.querySelector('progress').hidden=!running
  $('scanProgress').hidden=!running
  document.querySelector('#scanProgress small').hidden=!!r.verifying
  const logs=document.querySelector('#activity pre');logs.textContent=r.log.join('\n');logs.scrollTop=logs.scrollHeight
  lock(busy)
  if(running){
   $('scanStage').textContent=[r.mailbox,r.stage,r.phase].filter(Boolean).join(' • ')
   $('scanDetail').textContent=[r.detail,r.retry,'התחלה '+r.started,r.lastEvent&&'פעילות אחרונה '+r.lastEvent].filter(Boolean).join(' • ')
   if(!state&&!busy)await refresh(true)
  }else if(!busy&&!viewLoad&&(!state||wasRunning||changed)){
   await refresh()
   if(r.result&&!wasAutomatic){
    const failed=!r.result.startsWith('הפעולה הושלמה')
    message([r.result,r.summary].filter(Boolean).join('\n'),failed)
    if(r.verifying){
     const person=state.people?.[r.verifying]
     const help=failed?gmailLink(person?.project)+' • '+personalMode:
      'ההרשאה התקבלה, הכתובת אומתה, החיפוש הצליח והאסימון נשמר להפעלה הבאה.'
     $('message').insertAdjacentHTML('beforeend','<div><bdi>'+esc(person?.address)+'</bdi> • '+help+'</div>')
    }
   }
  }
  if(!busy&&!viewLoad)seenJob=r.run
  loadQuality()
 }catch(err){
  reconnectMessage='החיבור ליישום נקטע. מנסים להתחבר מחדש. אין להפעיל סריקה נוספת. '+err.message
  message(reconnectMessage,true)
 }finally{
  if(serial===pollSeq&&sessionStorage.getItem('local'))timer=setTimeout(poll,running?1000:3500)
 }
}
function updateYears(){
 const current=Number(new Intl.DateTimeFormat('en',{year:'numeric',timeZone:'Asia/Jerusalem'}).format(new Date()))
 const top=Number($('year').options[0]?.value||1899)
 for(let y=top+1;y<=current;y++)$('year').add(new Option(y,y),0)
 if(top===1899)$('year').value=String(current)
}
updateYears()
$('logo').innerHTML='<img src="/icon.svg" width="32" alt="">';$('export').innerHTML=icon('report')+' הכנת תיק להגשה'
click('export',()=>go('submit'));$('year').onchange=guard(async()=>{
 const oldSource=source,oldPackage=lastPackage,oldReview=reviewSource
 reviewSource=''
 lastPackage=null;source='';message()
 try{await refresh()}catch(err){source=oldSource;lastPackage=oldPackage;reviewSource=oldReview;throw err}
})
click('results',()=>go('home'))
click('refresh',refresh)
document.addEventListener('toggle',event=>{
 if(state?.qualityPendingDraw&&!event.target.open&&event.target.matches('.finding details')&&
    $('receipts')&&!document.querySelector('.finding details[open]'))draw()
},true)
window.addEventListener('focus',guard(async()=>{if(!viewLoad&&!qualityWork&&qualityAvailable()&&!$('query')?.value)await refresh(true)}))
if(key)poll()
else message('לפתיחה פרטית של הקבלות הפעילו את start.cmd מתיקיית היישום')
