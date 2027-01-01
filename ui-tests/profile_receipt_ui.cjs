/* Run against an expendable installation made by profile_receipt_ui.py. */
const assert = require('node:assert/strict')
const {spawn, execFileSync} = require('node:child_process')
const {lstatSync, mkdtempSync, readFileSync, readdirSync, rmSync} = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const readline = require('node:readline')
const {chromium} = require('playwright-core')

const [checkoutArg, dataArg, python, repetitions = '3'] = process.argv.slice(2)
const checkout = path.resolve(checkoutArg)
const data = path.resolve(dataArg)
assert(lstatSync(data).isDirectory())
assert.equal(readFileSync(path.join(data, '.synthetic-browser-profile'), 'ascii'), 'receipt-ui-seven-years-v2')
const work = mkdtempSync(path.join(os.tmpdir(), 'receipt-ui-profile-'))
const backup = path.join(work, 'seed')
const counts = {2020: 38, 2021: 62, 2022: 81, 2023: 101, 2024: 120, 2025: 139, 2026: 155}
const now = () => performance.now()
const ms = start => Math.round(now() - start)
const browserOptions = process.env.CHROME_PATH
 ? {executablePath: process.env.CHROME_PATH, args: ['--no-sandbox']}
 : {channel: 'chrome'}

async function ready(server) {
 const lines = readline.createInterface({input: server.stdout})
 try {
  for await (const line of lines) if (line.startsWith('http://127.0.0.1:')) return line
  throw Error('Local receipt server exited before binding')
 } finally {
  lines.close()
 }
}

async function configured(browser, requests) {
 const page = await browser.newPage()
 await page.clock.setFixedTime(new Date('2026-12-30T12:00:00Z'))
 page.setDefaultTimeout(120000)
 page.on('dialog', dialog => dialog.accept())
 page.on('request', request => {
  if (request.method() === 'POST') requests.push(new URL(request.url()).pathname)
 })
 return page
}

async function table(page, year, count = counts[year]) {
 await page.waitForFunction(({year, count}) => !viewLoad && +displayedYear === year &&
  document.querySelectorAll('#receipts tbody tr').length === count, {year, count})
}

async function opening(page, url, started) {
 await page.goto(url, {waitUntil: 'domcontentloaded'})
 await table(page, 2026)
 return {tableMs: ms(started), immediateAction: !!await page.locator('[data-number]').count()}
}

async function profile(index) {
 const requests = [], results = {}
 const launch = now()
 const server = spawn(python, [path.join(__dirname, 'profile_receipt_ui.py'), 'serve', checkout,
  data, path.join(work, 'settings-' + index), '--profile'], {stdio: ['ignore', 'pipe', 'inherit']})
 const exited = new Promise(resolve => server.once('exit', resolve))
 let browser
 try {
  const origin = await ready(server)
  results.serverMs = ms(launch)
  const key = readFileSync(path.join(work, 'settings-' + index, 'DonationReceiptsUI',
   readdirSync(path.join(work, 'settings-' + index, 'DonationReceiptsUI'))[0], 'launch'), 'ascii')
  const url = origin + '/#' + key
  browser = await chromium.launch(browserOptions)
  const cold = await configured(browser, requests)
  results.cold = await opening(cold, url, launch)
  const warm = cold
  await warm.goto('about:blank')
  results.warm = await opening(warm, url, now())
  results.switches = []
  for (const year of [2025, 2020, 2024, 2021, 2023, 2022, 2026]) {
   const start = now()
   await warm.selectOption('#year', String(year))
   await table(warm, year)
   results.switches.push({year, rows: counts[year], tableMs: ms(start)})
  }
  const refresh = now()
  const received = warm.waitForResponse(r => r.url() === origin + '/view')
  await warm.click('#refresh')
  await received
  await table(warm, 2026)
  results.refreshMs = ms(refresh)
  const open = now()
  const action = warm.getByRole('button', {name: 'השלמת מספר', exact: true})
  try {
   await action.click({timeout: 15000})
   await warm.locator('#numberValue').waitFor({timeout: 15000})
   results.openMs = ms(open)
  } catch (error) {
   if (error.name !== 'TimeoutError') throw error
   results.openMs = null
   results.openTimeoutMs = ms(open)
  }
  if (results.openMs !== null) {
   await warm.fill('#numberValue', '791001')
   const save = now()
   await warm.click('#numberSave')
   await warm.locator('#receipts tbody').getByText('791001', {exact: true}).waitFor({timeout: 60000})
   results.saveMs = ms(save)
   assert.equal(await warm.locator('[data-number]').count(), 0)
  } else {
   results.saveMs = null
  }
  const reviewStart=now()
  await warm.click('#n-review')
  await warm.locator('#reviewTable').waitFor()
  results.reviewMs=ms(reviewStart)
  const duplicateStart=now()
  const reviewAction=warm.locator('#reviewTable [data-review-pair]')
  if(await reviewAction.count())await reviewAction.first().click()
  else {
   await warm.click('#n-home')
   await warm.locator('[data-duplicate-review]').first().click()
  }
  await warm.locator('dialog[data-comparison]').waitFor({timeout:60000})
  results.duplicateReviewMs=ms(duplicateStart)
  await warm.click('dialog button[value=""]')
  results.qualityRequests = requests.filter(request => request === '/quality').length
  console.log(JSON.stringify(results))
 } finally {
  if (browser) await browser.close()
  server.kill()
  await exited
 }
}

;(async () => {
 execFileSync(python, ['-c', 'import shutil, sys; shutil.make_archive(sys.argv[1], "zip", sys.argv[2])',
  backup, data])
 try {
  for (let i = 0; i < +repetitions; i++) {
   try { await profile(i) }
   finally {
    rmSync(data, {recursive: true, force: true})
    execFileSync(python, ['-c', 'import shutil, sys; shutil.unpack_archive(sys.argv[1], sys.argv[2])',
     backup + '.zip', data])
   }
  }
 } finally {
  rmSync(work, {recursive: true, force: true})
 }
})().catch(error => {console.error(error); process.exitCode = 1})
