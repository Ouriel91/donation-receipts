# קבלות לתרומות · v0.1.2-beta

**גרסת בטא ל־Windows x64 עם Python 3.14**

גרסת ייצוב של היישום המקומי, המבוססת על השינויים שמוזגו ב־PR #16.

## שיפורים בגרסה זו

- בירור כפילויות והתאמה בין קבלות שכבר פורסמו, כולל השוואה מפורשת של מסמכי המקור, שמירת תיקונים ידניים, אישור איחוד או אישור תרומות נפרדות.
- עריכת קבלות שפורסמו ותיקון סכומים, תאריכים ופרטים נוספים תוך שמירת היסטוריית השינויים והראיות. תיקונים מעדכנים את הדוחות הרלוונטיים.
- שיפור זיהוי סכומי התרומה הנוכחית והבחנה בין סכום כספי, כמות וסכום שנתי מצטבר. מקרים עמומים מופנים לבדיקה ידנית.
- שיפור זמני התגובה של הממשק והפחתת בדיקות איכות אוטומטיות בעת ניווט. אפשר לבצע בדיקה ממוקדת לפי הצורך.
- תמיכה בבחירת שנת 2027, תכנון סריקה מלאה (FULL) ועדכון מצטבר (Delta), ושיפור עקביות הדוחות שפורסמו, דוח COMBINED והייצוא.

## בדיקות קבלה ומגבלות האימות

- בדיקות ה־CI המתארח עברו בגרסת MAIN שמיזגה את תיקוני הייצוב.
- בעל ההתקנה השלים בדיקות קבלה ב־Windows בהתקנה קיימת, כולל בירור כפילויות, עריכה ידנית ותיקוני סכומים, ביצועי ממשק, בחירת 2027, תכנון FULL ו־Delta, ביצוע Delta בפועל, עקביות דוחות וייצוא.
- המשימה המתוזמנת הופעלה בהצלחה עבור שתי תיבות הדואר. הניסיון הראשון שהופעל לפי זמן הסתיים בקוד 3, ובהפעלה הבאה המשימה הצליחה. השעה היומית הוחזרה ל־09:00. אימות הרצה ללא התערבות בשעה זו עדיין נדרש.
- התקנה נקייה מחבילת הגרסה החדשה לא נבדקה ב־Windows. הבדיקות הקודמות של המערכת נערכו בפרופיל Windows אחד. חזרה משינה, כניסה מחדש, פרופיל נוסף ומחשב נפרד עדיין דורשים אימות.

## מגבלות הבטא

- הטיפול בקבלות שבוטלו נדחה לגרסה עתידית. יש לבדוק ידנית ביטולים, סכומים, זכאות ומסמכי מקור לפני הכנת התיק והגשתו.
- התאמות בין תיבות שונות עשויות לדרוש בירור ידני. בדוח המאוחד כפילות בין תיבות עלולה להישאר בלתי פתורה במקרים שבהם קיימת החלטה קודמת על תרומות נפרדות.
- יש לגבות את היישום, מרחב הנתונים וההגדרות לפני שדרוג. הנתונים המקומיים רגישים ואינם מוצפנים בידי היישום. יש לשמור את הגיבויים במקום פרטי ולבדוק את התזמון לאחר השדרוג.

ההפצה כוללת קובצי מקור ציבוריים בלבד, ללא סביבת Python מותקנת או נתוני משתמש. אמתו את SHA-256 של הארכיון מול קובץ האימות המצורף. ראו [מדריך ההתקנה והשדרוג](README.md).

## היסטוריית גרסאות

## קבלות לתרומות · v0.1.1-beta

**גרסת בטא ל־Windows x64 עם Python 3.14** · 22 בדצמבר 2026

- בחירת מרחב פרטי והגדרה נפרדת לכל חשבון Gmail.
- קישור ישיר לעדכון מאגר העמותות באתחול הראשון ורענון שבועי באוטומציה.
- בירור זכאות ליום התרומה וייבוא מודרך של מסמך רשמי. תיקון מעדכן את הדוחות המקומיים.
- הצגה נפרדת של פער בכיסוי שנתי ושל דוח מקור שאבד.
- יומן פעילות לפי חשבון ושלב והשלמת עדכון מצטבר שהוחמץ. התזמון פועל כשהמשתמש מחובר, גם כשהממשק סגור.

לפני שדרוג גבו את המרחב, ההגדרות והיישום. עדכנו באותה תיקייה ובדקו את התזמון. לתזמון ישן אשרו את השעה מחדש. ראו [מדריך](README.md).

מגבלות בטא כוללות חזרה משינה וכניסה ממשית מחדש, פרופיל Windows נוסף ופתיחת התיק במחשב נפרד. יש לבדוק את המסמכים והסכומים לפני הגשה. התיק נשאר במחשב.

## Previous release history

## Donation Receipts v0.1.0-beta

**Windows x64 source prerelease · 21 December 2026.** No hosted service or scheduled task is installed. No user data, runtime, downloaded registries, test login or virtual environment is included.

## What changed

Review Center and Manual Uploads now precede Automation. The guide explains how to verify a receipt in the original Gmail message, upload the PDF and mark the message handled after confirming intake.

The Hebrew guide and navigation follow the household workflow. The automation panel shows the execution directory and recovery steps. Reporting uses one portal confirmation from 2026 onward. Legacy decisions remain in the event log. Partial confirmations and changed evidence require review. Earlier years retain the existing credit calculations.

## Scope

- Gmail identity is checked before a new token is saved. Consent requires an explicit verification action. Reconnect the affected mailbox after an authentication error.
- Optional daily Delta runs under the signed-in Windows account. Configure it from אוטומציה ועדכונים. The browser and the local server may be closed. The installer leaves scheduling off.
- Complete the initial attended Delta before scheduling. A task uses the existing workspace and refuses an uninitialized scan range. Missed starts are eligible for catch-up after sign-in, which has not been verified live. A conflicting task prevents activation.

- Hebrew Windows UI for one household, separately authorized Gmail mailboxes, manual intake, annual reports and export.
- Read-only navigation during scans, reconnection to a running UI process, source-specific review and preserved decisions.
- Annual household potential uses the approved unique basis, independent of PDF numbers. From 2026, manual portal confirmations distinguish confirmed and outstanding amounts. No personal portal connection. See [rules](TAX_RULES.md).
- The source is packaged for Windows x64 and Python 3.14. Installation requires the exact pinned wheels and internet access. Use [README.md](README.md) first. [CLI.md](CLI.md) is optional technical documentation.

## Known beta limitations

- Installation and scheduling were tested under one Windows login. A separate login on the same computer was not tested. Multiple Gmail accounts in one household are supported.
- The owner accepted 46 existing development test failures for this beta. The same 46 failed in the paired baseline and release comparison. These cover legacy extraction, path handling, Windows privileges, test fixtures and related checks. The isolated application acceptance run passed 38 tests and seven subtests.
- Confirm changes before refreshing the dashboard. Refreshing may discard unsaved selections.

## Boundaries

The app stores sensitive unencrypted data locally. Keep backups private. Existing installations retain their paths. Back up the entire data directory and user settings before updating, close the UI when idle and update only application files in place. Never copy an installed directory to a repository. Keep the default data location outside the program. Do not use a shared or synced location.

A closed browser can reconnect while the server is running. A stopped process requires an authorized restart and checkpoint recovery. Only one local instance can bind the default port. Inspect pending reviews, eligibility, payer identity and digital records before submitting anything. Preparing a package does not file a return.

See [dependency inventory](DEPENDENCIES.md) and [distribution restrictions](THIRD_PARTY_NOTICES.md). The source ZIP is unsigned. Verify the SHA-256 against the release checksum.

## תיקון עדכון מצטבר לאחר גרסת הבטא

עותקים מאומתים של אותה תרומה נספרים פעם אחת. אם שתי שורות כבר פורסמו, הסנכרון עשוי להיעצר עד לגיבוי, תצוגה מקדימה ואישור התיקון המקומי. שורות כפולות נשמרות מוסתרות עם התיקונים הידניים שלהן.
