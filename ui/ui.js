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
async function api(action,data={}){
 const res=await fetch('/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Local':key},body:JSON.stringify({year:+$('year').value,...data})})
 if(res.status===403){
  sessionStorage.removeItem('local')
  throw Error('החיבור הסתיים. פתחו את היישום שוב דרך start.cmd')
 }
 if(!res.ok)throw Error((await res.json()).error||'יש לרענן את הדף')
 return ['excel','pdf'].includes(action)?res.blob():res.json()
}
function guard(fn){return async e=>{try{await fn(e)}catch(err){message(err.message,true);window.scrollTo(0,0)}}}
function click(id,fn){if($(id))$(id).onclick=guard(fn)}
function table(head,rows,empty){
 return rows.length?'<table><thead><tr>'+head.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table>':'<div class="empty">'+empty+'</div>'
}
async function download(report){
 const url=URL.createObjectURL(await api('excel',{report})), a=document.createElement('a')
 a.href=url;a.download='donations-'+$('year').value+'-'+report.replace('.','')+'.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)
}
function go(to){window.scrollTo(0,0);if(page==='submit')lastPackage=null;source='';page=to;if(to==='scan')selected='*';message(state.warning||'',!!state.warning);render()}
let source='', lastPackage
const pendingCount=()=>state.potential.filter(r=>!r[5]).length
const accountLabel=a=>{
 const p=state.people[a]
 return p?[...new Set([p.name,p.address])].join(' • '):({manual:'העלאה ידנית',combined:'כל הבית','.potential':'הודעות לטיפול'})[a]||'מקור לא מזוהה'
}
const display=a=>esc(accountLabel(a))+(a&&a===state.workspace.primaryAccount?' • ראשית':'')
const options=()=>[...state.accounts,'manual'].map(a=>'<option value="'+esc(a)+'" '+(a===source?'selected':'')+'>'+display(a)+'</option>').join('')
function gettingStarted(){
 const shot=(file,label)=>'<details class="sample"><summary>דוגמה • '+label+'</summary><a href="/help/'+file+'.png" target="_blank" rel="noopener"><img loading="lazy" alt="'+label+' עם נתוני הדגמה" src="/help/'+file+'.png"></a></details>'
 const setup=state.setup?card('<h2>איפה לשמור את הנתונים?</h2><p>כאן יישמרו הגדרות החיבור הפרטיות, קבלות, דוחות, תיקים להגשה ומצב הסריקות של בני הבית. התיקייה המוצעת נפרדת מקובצי התוכנה.</p>'+
 field('תיקייה חדשה במחשב','<input id="location" dir="ltr" value="'+esc(state.suggested)+'">')+
 '<small>אפשר להשאיר את ההצעה או להקליד שם חדש בתוך תיקייה פרטית קיימת בפרופיל Windows. הימנעו מתיקיות משותפות או מסונכרנות. הבחירה נשמרת להתקנה זו.</small>'+
 '<div class="actions">'+btn('chooseLocation','יצירת תיקייה והמשך','check',true)+btn('useDefault','חזרה להצעה')+'</div>'):''
 return setup+card(`<h2>מההתקנה ועד לתיק ההגשה</h2>
 <ol class="guide">
 <li><b>מתקינים פעם אחת</b><p>לחצו לחיצה ימנית על קובץ ה־ZIP, בחרו ״חלץ הכול״ ופתחו את התיקייה שחילצתם. התקינו <a target="_blank" rel="noopener" href="https://www.python.org/downloads/windows/">Python 3.14 ל־Windows</a> עם מפעיל py. הגרסה שנבדקה היא 3.14.5. הפעילו את <bdi>install.cmd</bdi> והמתינו לסיום. בכל פתיחה הפעילו את <bdi>start.cmd</bdi> והשאירו את החלון פתוח. בפעם הראשונה אשרו את תיקיית הנתונים.</p></li>
 <li><b>מכינים חיבור אישי ב־Google</b><p>בדקו לפי תמונת הפרופיל שנבחר החשבון שאת הדואר שלו רוצים לסרוק. <strong>לכל חשבון Google נדרשת הגדרה נפרדת.</strong> גם לבן או לבת הזוג חוזרים על שלבי ההגדרה והאימות מתוך החשבון שלהם.</p>
 <p>פתחו את <a href="https://console.cloud.google.com/auth/overview/personal" target="_blank" rel="noopener">ההגדרה האישית ב־Google</a>. צרו פרויקט במצב Personal, בחרו <bdi>Desktop app</bdi>, אשרו את התנאים ולחצו על Continue. בחלון פרטי החיבור שנפתח לחצו על <bdi>Download JSON</bdi> ושמרו את הקובץ.</p>
 <p>פתחו את <a target="_blank" rel="noopener" href="https://console.cloud.google.com/apis/library/gmail.googleapis.com">Gmail API</a>, ודאו למעלה שנבחר <strong>אותו פרויקט</strong> ולחצו על Enable. השימוש ב־<a href="https://developers.google.com/workspace/guides/quota-usage-tiers" target="_blank" rel="noopener">Standard Tier</a> חינם בגבולות המכסה, ללא חשבון חיוב בתשלום וללא כרטיס אשראי.</p></li>
 <li><b>נותנים שם למרחב הביתי</b><p>ב״חשבונות Gmail״ אפשר לשמור את שם המרחב ואת שם בעליו במחשב. אחרי אימות מול Google אפשר לבחור במפורש תיבה ראשית של בעל המרחב. הבחירה לתצוגה בלבד ואינה מקנה גישה לתיבות נוספות. דוח הבית מאחד את הקבלות הידניות ואת כל התיבות. אפשר לסנן לפי מקור. חיבור כל תיבה נוספת דורש אישור מבעליה.</p></li>
 <li><b>מחברים את התיבה</b><p>ב״חשבונות Gmail״ הזינו את הכתובת הראשית, בחרו את קובץ ה־JSON ולחצו על ״שמירת חשבון״. לצד הכתובת לחצו על ״אימות מול Google״. בחרו בחשבון שיצר את החיבור ואשרו גישה לקריאה בלבד. סיסמה מזינים רק באתר Google. אין לשתף קובצי חיבור או אסימוני גישה. לפני הסריקה הראשונה לחצו על ״עדכון מאגר״.</p>${shot('accounts','חשבונות Gmail')}</li>
 <li><b>בוחרים שנה וסורקים</b><p>סגרו דוחות פתוחים ב־Excel. בחרו למעלה ״שנת מס״. במסך ״סריקת Gmail״ בחרו ״סריקה שנתית מלאה״ ותיבה אחת או ״כל התיבות יחד״. לחצו על ״הצגת תכנית סריקה״ ואז על ״אישור והפעלת סריקה״. החיפוש לפי שנת קבלת ההודעה. אם הקבלה הגיעה באיחור, בדקו גם את השנה הבאה.</p>
 <p>בעדכון שוטף בחרו ״עדכון מצטבר״. כל התיבות המחוברות נבחרות יחד. בתכנית תראו טווח נפרד לכל תיבה. בלי תאריך שמור מתחילים ב־1 בינואר השנה לפי השעון של התיבה. רק ההפעלה שומרת את הבחירה. בעדכונים הבאים החיפוש חופף עד 48 שעות וממשיך גם במעבר שנה. לחיפוש מוקדם יותר בחרו תיבה אחת ופתחו ״הגדרות מתקדמות״. בזמן סריקה אפשר לעבור בין המסכים ולקרוא דוחות שמורים. אם הדפדפן נסגר, פתחו שוב דרך start.cmd. השאירו את חלון התוכנה פתוח.</p>${shot('scan','תכנית סריקה')}</li>
 <li><b>עוברים על ״מרכז בדיקה״</b><p>בחרו תיבת מקור לסינון שתי הרשימות. ב״לבדיקה״ נמצאים מסמכים שכבר התקבלו ודורשים בירור. פתחו את ה־PDF והשוו למקור לפני תיקון. ב״הודעות לטיפול״ עשויות להיות קבלות על תרומות, בקובץ מצורף או בקישור. ההודעה עצמה אינה נספרת כתרומה.</p>
 <p>פתחו את ההודעה המקורית ב־Gmail ובדקו שזו קבלה על תרומה. אם היא חסרה בדוח, הורידו את קובץ ה־PDF והוסיפו אותו דרך ״העלאת קבלות ידנית״. ״ממתין לבדיקה״, ״להורדה״ ו״הורד״ משאירים אותה בתור. רק לאחר שווידאתם שהקבלה נקלטה בדוח המאוחד, חזרו להודעה ובחרו ״נקלט״. אם הקבלה כבר בדוח, גם מהעלאה ידנית, סמנו ״כבר קיים״. אם אין קשר לתרומה סמנו ״לא רלוונטי״. לחצו על ״שמירה״. הודעות שטופלו נשמרות ב״היסטוריה״.</p></li>
 <li><b>העלאת קבלות ידנית</b><p>העלאה ידנית משלימה את הסריקה ב־Gmail. הורדתם קבלה מאתר או מקישור בהודעה? קיבלתם PDF ב־WhatsApp או מצאתם קובץ ישן? שמרו אותו במחשב, פתחו ״העלאת קבלות ידנית״, בחרו בקבצים ולחצו על ״קליטה ועדכון הדוח המאוחד״.</p></li>
 <li><b>אוטומציה ועדכונים</b><p>לאחר עדכון מצטבר ראשון לכל תיבה, בחרו ״שעה מקומית״ ולחצו על ״הפעלת עדכון אוטומטי״. בדקו את הרשימה לפני האישור. אחרי הוספת תיבה חדשה נדרש עדכון מצטבר ידני לפני שהתזמון יוכל להמשיך לכל התיבות. השאירו את המחשב פועל ואת חשבון Windows מחובר. אפשר לנעול את המסך ולסגור את היישום והדפדפן. בדקו את התוצאה ואת ההפעלה הבאה באמצעות ״רענון״.</p></li>
 <li><b>בודקים את הסכום</b><p>ב״סקירה שנתית״ אפשר לסנן לפי מקור. ב״דוחות וייצוא״ תמצאו דוח לכל תיבה, דוח לקליטה ידנית ורשימת הודעות אפשריות. הדוח המאוחד מציג את תרומות הבית אחרי איחוד כפילויות. אין לחבר את סכומי דוחות המקור.</p></li>
 <li><b>בודקים דיווח משנת 2026</b><p>ב״סקירה שנתית״ לחצו על ״בדיקת תרומות שדורשות טיפול״. השוו את הקבלה ל<a target="_blank" rel="noopener" href="https://www.gov.il/he/service/personal_area_taxes">אזור האישי של רשות המסים</a>. בעמודת ״דיווח דיגיטלי״ פתחו את המצב, בחרו ״אומת באזור האישי״ רק לאחר התאמה ולחצו על ״שמירה״. היעדר מספר מחייב בדיקה ואינו פוסל קבלה. תיבת המקור אינה הוכחה לזהות התורם. אישור סעיף 46 נבדק בנפרד.</p></li>
 <li><b>מכינים תיק</b><p>לחצו על ״הכנת תיק להגשה״, בדקו למי שייכת כל קבלה והסירו סימון מקבלות שאינן מיועדות להגשה. לחצו על ״יצירת תיק חדש״ ואז על ״פתיחת התיקייה״. דוח Excel כולל את כל השנה. רק קובצי ה־PDF שבתיקיית ״להגשה״ נבחרו. אל תצרפו קבצים מתיקיית ״לבירור בלבד״. כל תיק נשמר בתיקיית שנת המס עם תאריך ושעה. ב״דוחות וייצוא״ תמצאו את ״היסטוריית הגשות״ לכל השנים.</p>${shot('submit','בחירת קבלות להגשה')}</li>
 </ol>`+(state.setup?'':btn('connect','מעבר לחשבונות Gmail','accounts',true)))
}
function receiptList(){
 return card('<div class="line"><h2>קבלות לפי מקור</h2><span class="tag" id="found"></span></div><div class="actions">'+
 field('חיפוש','<input id="query" placeholder="עמותה, מספר או תאריך">')+
 field('סעיף 46','<select id="approval"><option value="">הכול</option><option value="yes">מאושר</option><option value="no">לבירור</option></select>')+
 (state.creditInfo.year>=2026?field('דיווח דיגיטלי','<select id="digitalFilter"><option value="">הכול</option><option value="number">זוהה מספר דיווח</option><option value="attention">נדרש אימות</option><option value="confirmed">אומת באזור האישי</option></select>'):'')+
 field('מיון','<select id="sort"><option value="date">החדשות תחילה</option><option value="amount">סכום גבוה תחילה</option><option value="org">שם העמותה</option></select>')+'</div><div class="scroll" id="receipts"></div>')
}
function draw(){
 const rows=filtered().filter(matchesFinding).filter(r=>[r.org,r.number,r.receipt,r.tax,...r.sources.map(x=>accountLabel(x[0])),r.day,r.money].join(' ').toLowerCase().includes($('query').value.trim().toLowerCase())&&(!$('approval').value||r.eligible===($('approval').value==='yes')))
 rows.sort((a,b)=>$('sort').value==='org'?a.org.localeCompare(b.org,'he'):$('sort').value==='amount'?b.money-a.money:b.iso.localeCompare(a.iso))
 $('found').textContent=rows.length+' קבלות'
 $('receipts').innerHTML=table(['עמותה ומספר','קבלה','תאריך','סכום','תיבת מקור או העלאה','סעיף 46',...(state.creditInfo.year>=2026?['דיווח דיגיטלי']:[]),'מקור ותיקון'],rows.map(r=>[
 '<b>'+esc(r.org)+'</b><br><small>'+esc(r.number)+'</small>',esc(r.receipt),esc(r.day),price(r.money),r.sources.map(x=>display(x[0])).join(', ')+(r.sources.some(x=>x[0]==='manual')?'<br><small>תורם: '+esc(r.donor||'לא ידוע')+'</small>':''),
 '<span class="pill '+(r.eligible?'yes':'')+'">'+esc(r.status)+'</span>'+proofs(r.proof),...(state.creditInfo.year>=2026?[findingCell(r)]:[]),
 pdfButton(r.id)+r.sources.map(([a,p,h])=>h.split(',').map(sha=>'<button class="link" data-sha="'+esc(sha)+'" data-account="'+esc(a)+'">בדיקת מספר • '+display(a)+'</button>').join('')).join('')]),'אין קבלות תואמות')
 if(running)lock(busy)
}
function filtered(){return state.rows.filter(r=>!source||r.sources.some(x=>x[0]===source))}
function proofs(items){
 return items.length?'<details><summary>מקור האישור</summary>'+items.map(e=>'<p>'+esc(e.source_url)+' • '+esc(e.retrieved_at.slice(0,10))+'</p>'+e.approval_periods.map(p=>'<bdi>'+esc(p.join(' – '))+'</bdi>').join('<br>')).join('')+'</details>':''
}
function pdfButton(id,review=false){return '<button data-pdf="'+esc(id)+'" data-review="'+review+'">PDF</button>'}
function submitPage(){
 if(lastPackage)return card('<span class="tag">התיק הוכן בהצלחה</span><h2>'+lastPackage.count+' קבלות להגשה • '+price(lastPackage.total)+'</h2><p>'+lastPackage.excluded+' קבלות לבירור נשמרו בנפרד. אין לצרף אותן להגשה.</p><bdi>'+esc(lastPackage.path)+'</bdi>'+btn('openPackage','פתיחת התיקייה','report',true)+btn('backHome','חזרה לסקירה','home'))+historyPanel()
 const rows=state.rows.filter(r=>r.eligible)
 return card('<h2>בחירת קבלות מכל המקורות • '+$('year').value+'</h2><p>כל תרומה נספרת פעם אחת. הדוח כולל את כל השנה ומסמן את הבחירה. קבלות שלא אושרו נשמרות בנפרד לבירור בלבד. לפני הגשה בדקו למי שייכת כל תרומה.</p>'+
 '<div class="scroll">'+table(['להגשה','עמותה','תאריך','סכום','קבלה'],rows.map(r=>['<input type="checkbox" checked class="pick" value="'+esc(r.id)+'" aria-label="'+esc(r.org)+'">',esc(r.org),r.day,price(r.money),pdfButton(r.id)]),'אין קבלות עם אישור בתוקף. בדקו את הדוח והאסמכתאות.')+'</div>'+
 (rows.length?'<b id="picked"></b>'+btn('prepare','יצירת תיק חדש','report',true):'')+btn('reports','קבצים ודוחות','report'))
}
function evidenceCenter(){
 return card('<h2>חיפוש עמותה ואישורים היסטוריים</h2><p>הרישום במאגר מזהה את העמותה בלבד. לבדיקת מספר שגוי פתחו את הקבלה בסקירה ובחרו בבדיקת מספר. לאחר אישור תיקון או יבוא יש לבצע בדיקה מחדש.</p>'+
 field('שם או מספר עמותה','<input id="lookup">')+btn('findOrg','חיפוש במאגר','review')+'<div id="matches"></div>'+
 '<details><summary>יבוא אישור היסטורי</summary><p>בחרו קובץ ראיות JSON מאומת של המערכת. ודאו שהמקור הרשמי ומועדי האישור תואמים. אין להעלות כאן קובץ חיבור של Google.</p><input type="file" id="proof" accept=".json">'+btn('proofPreview','הצגת אישור לפני יבוא')+'</details>'+
 field('מקור לבדיקה מחדש','<select id="recheckAccount">'+options()+'</select>')+'<small>הבדיקה מעדכנת דוחות מקבלות שמורות ועשויה לשלוח מספרי עמותות לרשות המסים.</small>'+btn('recheck','בדיקה מחדש לפי תאריכי התרומות','check'))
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
 return card(reviewCounts()+'<div class="tabs">'+btn('reviewTab','לבדיקה • '+docs.length)+btn('potTab','הודעות לטיפול • '+items.filter(r=>!r[5]).length)+btn('historyTab','היסטוריה')+'</div><small>'+(manual?'מסמכים שהתקבלו ודורשים בירור. התור כולל גם מסמכים משנים אחרות.':'ההודעות עשויות לכלול קבלה על תרומה. פתחו את ההודעה המקורית ב־Gmail ובדקו את הקבלה. אם היא חסרה בדוח, הורידו את ה־PDF והוסיפו אותו דרך ״העלאת קבלות ידנית״. רק אחרי קליטה מוצלחת חזרו לכאן, בחרו ״נקלט״ ולחצו על ״שמירה״. לקבלה שכבר הייתה בדוח בחרו ״כבר קיים״.')+'</small><div id="reviewTable" class="scroll">'+
 (manual?table(['מקור','סיבה','מסמך'],docs.map(([a,why,ref,handle,sha,duplicate,donor])=>[display(a)+(a==='manual'?'<br><small>תורם: '+esc(donor||'לא ידוע')+'</small>':''),esc(reasons[why]||'יש להשוות למקור לפני הכללה בדוח')+(!sha&&state.accounts.includes(a)&&['unverified_donation_date','invalid_donation_amount','deferred_tax_year'].includes(why)?'<p>כדי להעביר את הקבלה לתור הטיפול, בצעו עדכון מצטבר לתיבה זו מתאריך שקודם להודעה. לאחר מכן חזרו לבדיקה.</p>':''),(handle?pdfButton(handle,true):esc(ref))+(sha&&handle?'<button data-decide="'+esc(sha)+'" data-account="'+esc(a)+'" data-reason="'+esc(why)+'">טיפול במסמך</button>':'')+(duplicate?'<button data-duplicate="'+esc(duplicate)+'">אישור עותק זהה</button>':'')+(a==='manual'&&why==='missing_or_ambiguous_date_or_amount'?'<button data-retry="'+esc(ref)+'">ניסיון זיהוי חוזר</button>':'')]),'אין פריטים לבדיקה'):
 table(['תאריך','מקור','הודעה','מצב טיפול'],rows.map(([day,title,status,n,url,done,a])=>[esc(day),display(a),url?'<a target="_blank" rel="noopener" href="'+esc(url)+'">'+esc(title||'פתיחה ב־Gmail')+'</a>':esc(title),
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
 click('proofPreview',async()=>{
  const file=$('proof').files[0]
  if(!file||file.size>100000)throw Error('יש לבחור קובץ ראיות קטן')
  let proof
  try{proof=JSON.parse(await file.text())}catch{throw Error('קובץ לא תקין')}
  const v=await api('evidence',{proof})
  if(confirm([v.name,proof.registration_number,proof.source_url,'תקופות אישור '+JSON.stringify(proof.approval_periods),'תקופות שלילה '+JSON.stringify(proof.denial_periods),'בדקתי את האישור הרשמי. לשמור?'].join('\n'))){
   await api('import-proof',{proof:v.proof});await refresh();message('הראיה נשמרה. כעת בצעו בדיקה מחדש')
  }
 })
 click('recheck',()=>begin('recheck',{account:$('recheckAccount').value}))
 $('content').onclick=guard(async e=>{
  const d=e.target.closest('button')?.dataset
  if(!d||busy||(running&&!d.pdf))return
  if(d.finding){
   const row=state.rows.find(r=>r.id===d.finding),box=e.target.closest('.finding')
   if(confirm('לשמור את מצב הדיווח לפי הבדיקה באזור האישי?')){
    await api('finding',{id:row.id,revision:state.revision,version:row.finding.version,portal:box.querySelector('.portal').value})
    await refresh();message('הממצאים נשמרו במחשב זה')
   }
   return
  }
  if(d.pdf){
   const win=window.open('about:blank','_blank')
   if(win)win.opener=null
   let raw
   try{raw=await api('pdf',d.review==='true'?{review:d.pdf}:{id:d.pdf})}catch(err){win?.close();throw err}
   const url=URL.createObjectURL(new Blob([raw],{type:'application/pdf'}))
   const link=document.createElement('a');link.href=url;link.download='receipt.pdf';if(win)win.location.replace(url);else link.click();setTimeout(()=>URL.revokeObjectURL(url),60000)
  }
  if(d.decide){
   const dialog=document.createElement('dialog')
   const canEdit=['unverified_donation_date','missing_or_ambiguous_date_or_amount','ambiguous_donation_amount','invalid_donation_amount','invalid_donation_date'].includes(d.reason)
   dialog.innerHTML='<div class="stack"><h2>טיפול במסמך</h2><p>בדקו את ה־PDF לפני שמירה. ההחלטה תישמר בהיסטוריה.</p>'+(canEdit?field('תאריך התרומה','<input id="correctDate" type="date">')+field('סכום בקבלה','<input id="correctMoney" type="number" min="0.01" step="0.01">')+btn('saveFields','שמירת תיקון',null,true):'')+btn('dismissDoc','זה אינו מסמך תרומה')+btn('cancelEdit','ביטול')+'</div>'
   document.body.append(dialog);dialog.showModal()
   dialog.onclose=()=>dialog.remove()
   click('cancelEdit',()=>dialog.close())
   const save=async dismiss=>{
    if(!dismiss&&(!$('correctDate').value||!$('correctMoney').value||!$('correctMoney').checkValidity()))return alert('בדקו את התאריך והסכום')
    if(!confirm(dismiss?'לסמן כמסמך שאינו תרומה?':'שמירת התיקון לפי הקבלה המקורית?'))return
    const request={sha:d.decide,account:d.account,reason:d.reason,dismiss}
    if(!dismiss)Object.assign(request,{date:$('correctDate').value,amount:$('correctMoney').value})
    dialog.close();lock(true)
    try{await api('review-fields',request);await refresh();message(d.account==='manual'?'ההחלטה נשמרה':'ההחלטה נשמרה. בצעו עדכון מצטבר לחשבון')}finally{lock(false)}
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
  if(d.sha){
   const p=await api('proposal',d)
   if(confirm('בדקו מול קבלת המקור. לשמור תיקון מ־'+(p.before||'מספר חסר')+' ל־'+p.value+' עבור '+p.name+'?')){
    await api('correct',{...d,value:p.value});await refresh();go('review');message('התיקון נשמר. בחרו בבדיקה מחדש עבור '+accountLabel(d.account))
   }
  }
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
 if(!connected.length)return card('כדי לסרוק יש לחבר תיבה ולאמת אותה מול Google. '+btn('start','חיבור חשבון Gmail','accounts',true))
 return '<div class="card form"><div class="tabs">'+btn('full','סריקה שנתית מלאה')+btn('delta','עדכון מצטבר')+'</div>'+
 field('תיבות לסריקה','<select id="account"><option value="*">'+(mode==='delta'?'כל התיבות המחוברות ('+connected.length+')':'כל התיבות יחד')+'</option>'+targets.map(a=>'<option value="'+esc(a)+'" '+(a===selected?'selected':'')+'>'+display(a)+'</option>').join('')+'</select>')+
 (connected.length<state.accounts.length?'<p>תיבות ללא חיבור פעיל אינן נכללות. לחיבור עברו לחשבונות Gmail.</p>':'')+
 (mode==='delta'?'<small>כל תיבה ממשיכה מהעדכון שלה. בתיבה חדשה החיפוש מתחיל ב־1 בינואר השנה, ללא תלות בשנת המס המוצגת.</small>'+
 '<details id="advanced"><summary>הגדרות מתקדמות • הרחבת החיפוש לאחור</summary><p>בחרו תיבה אחת למעלה. אישור הסריקה ירחיב את הכיסוי של התיבה גם לעדכונים הבאים.</p>'+
 field('חיפוש היסטורי החל מתאריך','<input type="date" id="floor">')+'</details>':'<p>חיפוש הודעות שהתקבלו בשנת '+$('year').value+' ויצירת דוחות שנתיים.</p>')+
 '<small>הסריקה כוללת קבלות אפשריות, קליטה ידנית ועדכון הדוח המאוחד. הבדיקה המקדימה מקומית בלבד.</small>'+btn('plan','הצגת תכנית סריקה','review')+'<div id="preview" hidden class="hint"></div><div id="runBox" hidden>'+btn('run','אישור והפעלת סריקה','scan',true)+'</div></div>'
}
function mailboxCard(a){
 const p=state.people[a]
 return '<div class="account"><div class="line"><bdi>'+esc(accountLabel(a))+'</bdi>'+
  '<span class="tag">'+(p.verified?'כתובת מאומתת • ':'')+esc(p.status)+'</span>'+
  btn('auth-'+a,'אימות מול Google','check',true)+'</div><div class="actions">'+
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
const labelsRun={preview_required:'נדרש עדכון מצטבר ראשון',success:'הצלחה',success_with_pending:'הצלחה • נשארו פריטים לבדיקה',partial:'השלמה חלקית',busy:'נדחה • המרחב בשימוש',failed:'כישלון',running:'הסריקה פועלת',interrupted:'הסריקה נקטעה',authentication_required:'נדרש אימות',retryable:'נדרש ניסיון נוסף'}
function stageLabel(name){
 const slot=name.match(/^account_(\d+)_(primary|potential_(\d+))$/)
 if(slot)return 'תיבה '+slot[1]+' · '+(slot[2]==='primary'?'קבלות':'הודעות לטיפול '+slot[3])
 return name==='manual'?'קליטה ידנית':name.startsWith('combined_')?'דוח מאוחד '+name.slice(9):'עדכון'
}
function automation(){
 return '<div class="stack"><section class="card stack" id="dailyDelta" aria-live="polite"></section>'+
 card('<h2>מה נדרש להפעלה?</h2><p>התזמון כבוי בהתקנה חדשה. לאחר אימות כל תיבה הפעילו עדכון מצטבר ראשון ואשרו את טווח החיפוש. לכל תיבה נשמרת נקודת המשך נפרדת.</p><p>אפשר לסגור את הדפדפן ואת חלון היישום ולנעול את המסך. <b>יש להישאר מחוברים לחשבון Windows שהפעיל את התזמון.</b> כשהמחשב כבוי לא תתבצע סריקה. Windows מוגדר לנסות להשלים הפעלה שהוחמצה כשיתאפשר. השלמה זו טרם נבדקה בפועל.</p>'+ '<p>לפני ההפעלה השלימו סריקה ראשונית לכל תיבה. אם נדרשת תצוגה מקדימה פתחו את סריקת Gmail ואשרו אותה שם.</p>'+btn('connect','ניהול חשבונות Gmail','accounts'))+'</div>'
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
  const problems=Object.entries(s.run?.problems||{}).map(([id,code])=>
   '<p role="alert">'+esc(state.people[id]?.name||id)+' — '+(code==='mailbox_mismatch'?
    'נבחר חשבון שגוי. בחרו את כתובת התיבה הרשומה באימות מול Google.':
    'נדרש חיבור מחדש דרך חשבונות Gmail.')+'</p>').join('')
  const stage=s.run?.stages||[],last=stage.at(-1)
  const outcome=s.running?'running':s.run?.status==='running'?'interrupted':s.code && !['partial','busy','preview_required','authentication_required'].includes(s.run?.status)?'failed':s.run?.status
  const details={taskName:'שם המשימה',executable:'קובץ הפעלה',app:'יישום',workspace:'מרחב פרטי',runtime:'נתוני פעילות',registry:'מאגר',receipts:'קבלות',reports:'דוחות',exports:'תיקי הגשה'}
  target.innerHTML='<div class="line"><h2>עדכון מצטבר יומי</h2><b class="tag">'+(s.enabled?'פעיל · '+esc(s.time):'כבוי')+'</b></div>'+
   '<p>כל התיבות המחוברות · <bdi>'+esc(people)+'</bdi></p><p>מיקום ההפעלה במחשב זה · <bdi dir="ltr">'+esc(s.app||'—')+'</bdi></p>'+
   (['failed','interrupted','partial','authentication_required','preview_required','busy'].includes(outcome)?'<p role="alert">'+esc(({authentication_required:'אמתו מחדש את התיבה במסך חשבונות Gmail.',preview_required:'הפעילו עדכון מצטבר ראשון במסך סריקת Gmail.',busy:'המתינו לסיום הפעולה הפעילה ואז רעננו.'})[outcome]||'בדקו את יומן ההפעלה, סגרו דוחות Excel פתוחים ובדקו את חיבור הרשת לפני עדכון מצטבר נוסף.')+'</p>':'')+
   '<div class="line"><span>הפעלה אחרונה <bdi>'+esc(s.last||'טרם הופעלה')+'</bdi></span><strong class="result '+(outcome==='success'?'good':outcome==='failed'?'bad':'')+'">'+esc(labelsRun[outcome]||(s.code===0?'הפעלה הסתיימה • אין פירוט':'אין תוצאה'))+'</strong><span>הפעלה הבאה <bdi>'+esc(s.next||'לא מתוכננת')+'</bdi></span></div>'+
   (s.running?'<p>מתבצע כעת · '+(last?esc(stageLabel(last.name)):'הכנה')+'</p>':'')+problems+
   (s.accountError?'<p role="alert">בדקו את הגדרות התיבות. אפשר להשבית את התזמון גם ללא פרטי החשבונות.</p>':'')+
   (s.conflict?'<p role="alert">קיים תזמון אחר. השביתו אותו לפני ההפעלה כאן.</p>':'')+
   '<div class="actions"><label>שעה מקומית <input id="dailyTime" type="time" required value="'+esc(s.time)+'" '+(s.running?'data-blocked disabled':'')+'></label>'+
   '<button class="primary" id="enableDaily" '+(s.running||s.conflict||!s.accounts.length?'data-blocked disabled':'')+'>'+(s.enabled?'עדכון השעה':'הפעלת עדכון אוטומטי')+'</button>'+
   '<button id="disableDaily" '+(s.running||!s.enabled?'data-blocked disabled':'')+'>השבתה</button><button id="reloadDaily">רענון</button></div>'+
   '<details id="dailyDetail" '+(expanded?'open':'')+'><summary>פרטים מתקדמים ויומן הפעלה מסונן</summary><dl>'+Object.entries(details).map(([k,title])=>'<dt>'+title+'</dt><dd dir="ltr">'+esc(s[k]||'—')+'</dd>').join('')+'</dl>'+
   '<h3>הפעלה אחרונה · קוד Windows '+esc(s.code??'—')+'</h3><ol>'+stage.map((x,i)=>'<li>'+esc(stageLabel(x.name))+' · '+esc((x.status==='running'&&!s.running?labelsRun.interrupted:labelsRun[x.status])||(i===stage.length-1&&s.running?'בביצוע':'התחיל'))+(x.started?' · <bdi>'+esc(x.started.slice(11,19))+'</bdi>':'')+'</li>').join('')+'</ol>'+(stage.length?'':'אין שלבים שמורים')+'</details>'
  click('enableDaily',()=>{
   const input=$('dailyTime')
   if(!input.reportValidity())return
   if(confirm('להפעיל עדכון מצטבר מדי יום בשעה '+input.value+' לכל התיבות המחוברות, כולל כל תיבה שתאושר בעתיד?\n'+people))return schedulePanel('enable',s.accounts)
  })
  click('disableDaily',()=>confirm('להשבית את העדכון האוטומטי?')&&schedulePanel('disable'))
  click('reloadDaily',()=>schedulePanel())
  if(s.running)scheduleTimer=setTimeout(()=>{if($('dailyDelta')===target)schedulePanel()},8000)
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

function accounts(){
 const primary=state.accounts.find(a=>a===state.workspace.primaryAccount)
 const rest=state.accounts.filter(a=>a!==primary)
 const linked=rest.filter(a=>state.people[a].connected)
 const pending=rest.filter(a=>!state.people[a].connected)
 return '<div class="stack">'+workspaceEditor(primary)+btn('goAutomatic','אוטומציה ועדכונים','automation')+
  '<section class="card stack" id="additionalMail"><div class="line"><h2>'+
  (primary?'תיבות Gmail מורשות נוספות':'תיבות Gmail מורשות במרחב')+'</h2><span class="tag">'+linked.length+'</span></div>'+
  '<small>כל תיבה מחוברת באישור נפרד של בעליה. הקבלות מכל התיבות ומהעלאות ידניות נכללות בדוח הביתי המשותף.</small>'+
  (linked.map(mailboxCard).join('')||'<p>אין כרגע תיבות נוספות מחוברות.</p>')+'</section>'+
  (pending.length?'<section class="card stack" id="pendingMail"><h2>תיבות שממתינות לחיבור או לאימות</h2>'+pending.map(mailboxCard).join('')+'</section>':'')+
 '<form id="add" class="card form" autocomplete="off"><h2>הוספת חשבון</h2><p>צרו לקוח Desktop במצב Personal והפעילו את Gmail API. ראו ״הדרכת משתמשים״ בתפריט. לאחר השמירה לחצו על אימות מול Google.</p><div class="two">'+field('כתובת Gmail של התיבה','<input required id="email" dir="ltr" type="email">')+'</div>'+field('קובץ JSON שהורדתם מ־Google','<input type="file" accept=".json" required id="json">')+'<small>הקובץ והאסימון נשמרים במחשב זה בלבד. הרשאה לקריאת Gmail בלבד. האימות בודק את הכתובת ומבצע חיפוש מוגבל ליום האחרון ללא הורדת תוכן.</small>'+btn('save','שמירת חשבון','accounts',true)+'</form>'+card('<h2>מאגר עמותות</h2><p>עדכון שמות העמותות מהמאגר הממשלתי. מומלץ לפני הסריקה הראשונה.</p>'+btn('registry','עדכון מאגר','down'))+'</div>'
}
function review(){
 const manual=tab==='review', reasons={candidate_duplicate_review:'חשד לכפילות',historical_duplicate_candidate:'חשד לכפילות עם קבלה קודמת',deferred_tax_year:'שנת מס אחרת',invalid_donation_amount:'סכום לא תקין',invalid_donation_date:'תאריך לא תקין',document_source_unavailable:'קובץ מקור חסר',review_required:'נדרשת בדיקה',source_report_missing:'דוח מקור חסר',unsupported_document:'מסמך לא מזוהה',organization_review:'נדרש זיהוי עמותה',ambiguous_receipt_identity:'מספר קבלה לא חד־משמעי',missing_or_ambiguous_date_or_amount:'תאריך או סכום חסר',ambiguous_donation_amount:'סכום לא חד־משמעי',duplicate_manual_receipt:'חשד לכפילות',unverified_source_or_date:'מקור או תאריך שלא אומתו'}
 return reviewBody({...reasons,ambiguous_cross_source_match:'נמצאה התאמה לא ודאית בין מקורות',unverified_donation_date:'תאריך התרומה לא אומת במסמך',manual_amount_review:'בדקו את הסכום מול הקבלה'})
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
   return [r.year,'<bdi>'+date.split('-').reverse().join('/')+' '+time+'</bdi>',r.count??'לא זמין',r.total==null?'לא זמין':price(r.total),btn('historyOpen'+i,'פתיחת התיקייה','report')]
  }),'עדיין אין תיקי הגשה בתיקייה זו')
  records.forEach((r,i)=>click('historyOpen'+i,()=>api('folder',{kind:'package',name:r.name})))
 }catch{panel.textContent='לא ניתן להציג את ההיסטוריה כרגע. נסו לרענן את הדף.'}
}

function reports(){
 return card(Object.entries(state.locations).map(([k,v])=>'<div class="line"><bdi>'+esc(v)+'</bdi>'+btn('open'+k,k==='receipts'?'פתיחת תיקיית הקבלות':k==='reports'?'פתיחת תיקיית הדוחות':'פתיחת תיקיית ההגשות','report')+'</div>').join(''))+card('<h2>דוחות לשנת '+$('year').value+'</h2><small>הקבצים כוללים מידע אישי. שמרו אותם בתיקייה פרטית. קישורים מקומיים עשויים לדרוש את מיקום הדוח המקורי.</small>'+ (state.files.map(a=>'<div class="line"><b>'+(a==='combined'?'דוח מאוחד • '+esc(state.workspace.name):display(a))+'</b><small>נשמר ב־<bdi>'+esc(state.fileDates[a])+'</bdi><span class="oldFile" hidden> • עותק שמור לפני סיום העדכון</span></small>'+btn('file-'+a,'הורדת Excel','down')+'</div>').join('')||'טרם הופקו דוחות לשנה זו')+btn('combine','עדכון דוח מאוחד','report',true))+historyPanel()
}
function render(){
 token=null
 $('household').hidden=!!state.setup
 if(!state.setup)$('household').textContent='מרחב ביתי • '+state.workspace.name+'  |  בעל המרחב • '+state.workspace.owner
 document.querySelector('header .actions').hidden=!!state.setup
 if(state.setup){
  $('nav').innerHTML='<button id="n-guide" class="active">'+icon('guide')+labels.guide+'</button>'
  $('title').textContent=labels.guide
  $('subtitle').textContent='נבחר תיקייה פרטית ונחבר את חשבון הדואר'
  $('content').innerHTML=gettingStarted()
  click('n-guide',()=>window.scrollTo(0,0))
  click('useDefault',()=>{$('location').value=state.suggested})
  click('chooseLocation',async()=>{
   lock(true)
   try{
    await api('configure',{path:$('location').value})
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
 $('content').innerHTML=({home,automation,guide:gettingStarted,submit:submitPage,scan,review,report:reports,accounts,upload:()=>'<div class="card form"><h2>הוספת קובצי PDF</h2><p>העלאה ידנית משלימה את הסריקה ב־Gmail ומאפשרת להוסיף גם קבלות מאתר, מ־WhatsApp או מהמחשב.</p><p>מצאתם קבלה ב״הודעות לטיפול״? פתחו את ההודעה המקורית ב־Gmail, בדקו שזו קבלה על תרומה והורידו את ה־PDF. העלו אותו כאן. רק לאחר שווידאתם שהקבלה נקלטה בדוח המאוחד, חזרו ל״מרכז בדיקה״, בחרו ״נקלט״ ולחצו על ״שמירה״.</p><p> עד 30 מגה בייט יחד. כל השנים הרלוונטיות יעודכנו. זיהוי סעיף 46 עשוי לשלוח מספר עמותה לרשות המסים.</p><label>שם התורם לכל הקבצים בבחירה (לא חובה)<input id="donor" maxlength="80" placeholder="לא ידוע"></label><small>השם נשמר כהערה פרטית בלבד. לתורמים שונים העלו כל קבוצה בנפרד. אין להסיק את שם התורם מכתובת הדואר.</small><input type="file" id="pdf" accept=".pdf" multiple>'+btn('import','קליטה ועדכון הדוח המאוחד','upload',true)+'</div>'})[page]()
 bindTools()
 if(page==='automation')schedulePanel()
 click('start',()=>go(state.accounts.length?'scan':'accounts'));click('manual',()=>go('upload'));click('inspect',()=>go('review'));click('reports',()=>go('report'))
 click('combine',()=>begin('combined'));click('registry',()=>begin('registry'))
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
  await refresh();message('החשבון נשמר. כעת לחצו על אימות מול Google')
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
let reconnectMessage="",running=false,seenJob='',pollSeq=0
function lock(v){
 busy=v
 for(const marker of document.querySelectorAll('.oldFile'))marker.hidden=!running
 const reads='#nav button,#refresh,#year,#results,#source,#query,#digitalFilter,#attention,#goAutomatic,#reloadDaily,#sort,#approval,#account,#full,#delta,#reviewTab,#potTab,#historyTab,[data-filter],[data-pdf],[id^="file-"],#start,#manual,#inspect,#reports,#backHome,#connect,#export'
 for(const el of document.querySelectorAll('button,input,select')){
  el.disabled=el.hasAttribute('data-blocked')||(v&&!el.matches('#nav button'))||(running&&!el.matches(reads))
 }
}

let displayedYear
async function refresh(){
 lock(true)
 try{
  const fresh=await api('view')
  const filters=page==='home'&&displayedYear===$('year').value
    ?['query','approval','digitalFilter','sort'].map(id=>[id,$(id)?.value]):[]
  if(!state)page=fresh.setup||(!fresh.accounts.length&&!fresh.files.length)?'guide':'home'
  state=fresh;displayedYear=$('year').value;render()
  if(filters.length&&$('receipts')){
   for(const [id,value] of filters)if($(id)&&value!==undefined)$(id).value=value
   draw()
  }
  if(state.warning)message(state.warning,true)
 }catch(e){
  if(displayedYear)$('year').value=displayedYear

  throw e
 }finally{lock(false)}
}
async function begin(action,data){
 lock(true);message()
 try{
  await api(action,data)
  running=true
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
  const wasRunning=running, changed=r.run!==seenJob
  running=r.busy
  $('activity').hidden=!running&&!r.log.length
  document.querySelector('progress').hidden=!running
  $('scanProgress').hidden=!running
  const logs=document.querySelector('pre');logs.textContent=r.log.join('\n');logs.scrollTop=logs.scrollHeight
  lock(busy)
  if(running){
   $('scanStage').textContent=[r.mailbox,r.stage,r.phase].filter(Boolean).join(' • ')
   $('scanDetail').textContent=[r.detail,r.retry,'התחלה '+r.started,r.lastEvent&&'פעילות אחרונה '+r.lastEvent].filter(Boolean).join(' • ')
   if(!state&&!busy)await refresh()
  }else if(!busy&&(!state||wasRunning||changed)){
   await refresh()
   if(r.result)message([r.result,r.summary].filter(Boolean).join('\n'),!r.result.startsWith('הפעולה הושלמה'))
  }
  if(!busy)seenJob=r.run
 }catch(err){
  reconnectMessage='החיבור ליישום נקטע. מנסים להתחבר מחדש. אין להפעיל סריקה נוספת. '+err.message
  message(reconnectMessage,true)
 }finally{
  if(serial===pollSeq&&sessionStorage.getItem('local'))timer=setTimeout(poll,running?1000:3500)
 }
}
const current=new Date().getFullYear()
for(let y=current;y>=1900;y--)$('year').add(new Option(y,y))
$('logo').innerHTML='<img src="/icon.svg" width="32" alt="">';$('export').innerHTML=icon('report')+' הכנת תיק להגשה'
click('export',()=>go('submit'));$('year').onchange=guard(async()=>{
 const oldSource=source,oldPackage=lastPackage,oldReview=reviewSource
 reviewSource=''
 lastPackage=null;source='';message()
 try{await refresh()}catch(err){source=oldSource;lastPackage=oldPackage;reviewSource=oldReview;throw err}
})
click('results',()=>go('home'))
click('refresh',refresh)
window.addEventListener('focus',guard(async()=>{if(!busy&&!running&&page==='home'&&!$('query')?.value&&!document.querySelector('.finding details[open]'))await refresh()}))
if(key)poll()
else message('לפתיחה פרטית של הקבלות הפעילו את start.cmd מתיקיית היישום')
