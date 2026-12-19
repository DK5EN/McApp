// Walk through the browser setup of a FRESH box (run.sh install) with Playwright, the way a
// beginner does it, and save the README screenshots. Fails if a step does not behave.
// Nothing can go on air: the machine has no node.
//
//   BASE=http://<machine ip> OUT=doc/reference/img node screenshots.mjs
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import path from 'node:path'

const webapp = process.env.WEBAPP_DIR ?? path.resolve(import.meta.dirname, '../../../../webapp')
const { chromium } = createRequire(path.join(webapp, 'package.json'))('@playwright/test')
const BASE = process.env.BASE
const OUT = process.env.OUT ?? '.'
assert(BASE, 'set BASE, for example http://192.168.139.10')

const station = async (page) => (await page.request.get(`${BASE}/api/station`)).json()
const shot = (page, name) => page.screenshot({ path: path.join(OUT, name) })

const browser = await chromium.launch({ args: ['--no-proxy-server'] })
const errors = []
async function open(width, height, colorScheme = 'light') {
  const ctx = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor: 2,
    colorScheme,
    serviceWorkers: 'block',
    locale: 'en-GB',
  })
  const page = await ctx.newPage()
  page.on('pageerror', (e) => errors.push(`${page.url()}: ${e.message}`))
  return page
}
const noOverflow = async (page) =>
  assert(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    'page is wider than the screen',
  )

try {
  const desk = await open(1280, 800)
  assert.equal((await station(desk)).configured, false, 'the box must be fresh')

  // 1. Opening the plain address leads to the setup page by itself.
  await desk.goto(`${BASE}/webapp/`)
  await desk.waitForURL('**/setup', { timeout: 30_000 })
  await desk.getByRole('heading', { name: 'Set up your station' }).waitFor()
  await desk.locator('#station-call').waitFor()
  await noOverflow(desk)
  await shot(desk, '5_Setup.png')

  for (const scheme of ['light', 'dark']) {
    const phone = await open(390, 844, scheme)
    await phone.goto(`${BASE}/webapp/`)
    await phone.waitForURL('**/setup', { timeout: 30_000 })
    await phone.locator('#station-call').waitFor()
    await noOverflow(phone)
    await shot(phone, `check-setup-phone-${scheme}.png`)
    if (scheme === 'dark') {
      await phone.getByTestId('later').or(phone.getByRole('button', { name: 'Later' })).first().click()
      await phone.waitForURL((u) => !u.pathname.endsWith('/setup'))
      await phone.waitForTimeout(3000)
      assert(!phone.url().endsWith('/setup'), 'Later must not bounce back')
    }
    await phone.context().close()
  }

  // 2. A wrong callsign is explained at the field, nothing is stored.
  await desk.locator('#station-call').fill('hello')
  await desk.getByRole('button', { name: 'Save' }).click()
  await desk.locator('#station-call-err').waitFor()
  await shot(desk, 'check-setup-error.png')
  assert.equal((await station(desk)).configured, false)

  // 3. Callsign plus the optional part.
  await desk.locator('#station-call').fill('dx9xx-99')
  await desk.getByText('Optional: position, city, info text').click()
  await desk.locator('#station-lat').fill('48,137')
  await desk.locator('#station-lon').fill('11,575')
  await desk.locator('#station-name').fill('München')
  await desk.locator('#station-info').fill('My "Node"')
  await noOverflow(desk)
  await desk.screenshot({ path: path.join(OUT, 'check-setup-filled.png'), fullPage: true })
  await desk.getByRole('button', { name: 'Save' }).click()
  await desk.getByText('All set').waitFor()
  const st = await station(desk)
  assert.deepEqual(
    [st.configured, st.call_sign, st.lat, st.lon, st.station_name, st.user_info_text],
    [true, 'DX9XX-99', 48.137, 11.575, 'München', 'My "Node"'],
  )

  // 4. Messages open, and a second, new browser no longer sees the setup page.
  await desk.getByRole('button', { name: 'Go to messages' }).click()
  await desk.waitForURL('**/messages/**')
  const second = await open(1280, 800)
  await second.goto(`${BASE}/webapp/`)
  await second.waitForTimeout(6000)
  assert(!second.url().endsWith('/setup'), 'a configured box must not show the setup page')
  await shot(second, 'check-messages.png')

  // 5. The Station card in Settings, in that second browser.
  await second.goto(`${BASE}/webapp/settings`)
  await second.locator('#station-call').waitFor({ timeout: 30_000 })
  assert.equal(await second.locator('#station-call').inputValue(), 'DX9XX-99')
  await noOverflow(second)
  await second.waitForTimeout(1500) // let the menu highlight finish fading in
  await shot(second, '6_Settings-Station.png')
  assert.deepEqual(errors, [], 'page errors')
  console.log('all steps passed')
} finally {
  await browser.close()
}
