// Installed Playwright CLI: run-code --filename tests/browser_media.js
// Requires create_browser_fixtures.py and the loopback server. Provider responses
// are controlled; playback/download bytes come from real generated API jobs.
async (page) => {
  const base = 'http://127.0.0.1:8765'
  const fixtures = await (await page.request.get(base + '/assets/ui-fixtures.json')).json()
  const results = []
  const check = (condition, message) => { if (!condition) throw new Error(message) }
  const browser = page.context().browser()
  for (const profile of [
    { name: 'desktop', viewport: { width: 1440, height: 1000 } },
    { name: 'android-layout', viewport: { width: 393, height: 851 }, isMobile: true, hasTouch: true },
    { name: 'iphone-layout', viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true },
  ]) {
    const { name, ...options } = profile
    const context = await browser.newContext({ ...options, acceptDownloads: true })
    context.setDefaultTimeout(10000)
    const tab = await context.newPage()
    let mode = 'slow', submits = 0, analysis = 0
    let release, unhang
    const held = new Promise(resolve => { release = resolve })
    await tab.route('**/api/capabilities', async route => {
      if (mode === 'slow') await held
      if (mode === 'hang') await new Promise(resolve => { unhang = resolve })
      if (route.request().failure()) return
      if (mode === 'fail') return route.fulfill({ status: 503, json: { detail: 'Controlled outage' } })
      return route.fulfill({ json: { ...fixtures.caps, media: mode !== 'disabled' } })
    })
    await tab.route('**/api/jobs', async route => {
      if (route.request().method() !== 'POST') return route.continue()
      const body = route.request().postData()
      const options = JSON.parse(body.split('name="options"')[1].split('\r\n\r\n')[1].split('\r\n')[0])
      if (options.action === 'analyze') {
        analysis++
        const photos = options.url.includes('/photo/')
        return route.fulfill({ json: { id: 'controlled-analysis-' + analysis, status: 'completed', stage: 'Complete',
          detail: { platform: 'TikTok', kind: photos ? 'photos' : 'video', title: 'Controlled sample',
            duration: 2, heights: [360, 480], audio: true, photoCount: 1, thumbnailIndex: 0 },
          results: fixtures.photo.results } })
      }
      submits++
      const job = options.format === 'mp3' ? fixtures.audio : options.format === 'photo' ? fixtures.photo
        : options.format === 'zip' ? fixtures.zip : options.height === '480' ? fixtures.landscape : fixtures.portrait
      return route.fulfill({ json: job })
    })
    try {
      await tab.goto(base + '/tools/media')
      await tab.getByText('Connecting to the processing server…', { exact: true }).waitFor()
      check(await tab.getByRole('button', { name: 'Retry connection' }).count() === 0, 'Loading shown as failure')
      if (name === 'desktop') {
        await tab.getByText(/Free hosting may be starting up/).waitFor({ timeout: 15000 })
      }
      mode = 'fail'; release()
      await tab.getByRole('button', { name: 'Retry connection' }).waitFor()
      mode = 'disabled'
      await tab.getByRole('button', { name: 'Retry connection' }).click()
      await tab.getByText('The media downloader is disabled on this server.', { exact: true }).waitFor()
      check(await tab.getByRole('button', { name: 'Retry connection' }).count() === 0, 'Disabled confused with outage')
      if (name === 'desktop') {
        mode = 'hang'
        await tab.clock.install()
        await tab.reload()
        await tab.getByText('Connecting to the processing server…', { exact: true }).waitFor()
        await tab.clock.fastForward(90001)
        await tab.getByRole('button', { name: 'Retry connection' }).waitFor()
        mode = 'ready'; unhang()
      }
      mode = 'ready'
      await tab.reload()
      const input = tab.getByRole('textbox', { name: 'Media URL' })
      await input.fill('https://www.tiktok.com/@fixture/video/123')
      await tab.getByRole('button', { name: 'Analyze link', exact: true }).click()
      await tab.getByRole('heading', { name: 'Controlled sample' }).waitFor()
      check(await tab.getByRole('img', { name: 'Media thumbnail' }).isVisible(), 'Missing thumbnail')
      check(await tab.getByText('TikTok · 2 seconds', { exact: true }).isVisible(), 'Missing duration')
      await tab.getByRole('button', { name: 'Prepare video preview' }).click()
      const video = tab.getByLabel('Prepared MP4 preview')
      await video.waitFor()
      await video.evaluate(async element => {
        if (element.readyState < 1) await new Promise((resolve, reject) => {
          element.addEventListener('loadedmetadata', resolve, { once: true })
          element.addEventListener('error', reject, { once: true })
        })
        if (!element.controls || !element.playsInline || element.muted || element.videoHeight <= element.videoWidth) throw new Error('Portrait/audio controls missing')
        await element.play()
        element.currentTime = .8
      })
      await tab.waitForFunction(() => { const v = document.querySelector('.media-result video'); return v && v.currentTime >= .8 && !v.paused })
      await video.evaluate(element => { element.pause(); element.volume = .5 })
      const range = await tab.request.get(base + fixtures.portrait.results[0].preview, { headers: { Range: 'bytes=0-127' } })
      check(range.status() === 206 && range.headers()['content-range'].startsWith('bytes 0-127/'), 'Seeking byte range unsupported')
      const beforeSave = submits
      const saved = tab.waitForEvent('download')
      await tab.getByRole('link', { name: 'Download', exact: true }).click()
      check(await (await saved).failure() === null, 'Prepared download failed')
      check(submits === beforeSave, 'Saving reprocessed the source')
      const capability = await video.evaluate(element => ({ fullscreen: typeof element.requestFullscreen === 'function' || typeof element.webkitEnterFullscreen === 'function' }))
      check(capability.fullscreen, 'No fullscreen API')
      if (name === 'desktop') {
        await video.evaluate(async element => { await element.requestFullscreen() })
        check(await tab.evaluate(() => !!document.fullscreenElement), 'Fullscreen failed')
        await tab.evaluate(() => document.exitFullscreen())
      }
      await tab.screenshot({ path: 'output/playwright/preview-' + name + '.png', fullPage: true })
      check(await tab.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Horizontal overflow')
      await tab.getByLabel('Resolution', { exact: true }).selectOption('480')
      check(await tab.locator('.media-result video').count() === 0, 'Resolution retained stale preview')
      await tab.getByRole('button', { name: 'Prepare video preview' }).click()
      await video.waitFor()
      await tab.waitForFunction(() => { const v = document.querySelector('.media-result video'); return v && v.videoWidth > v.videoHeight })
      await tab.getByLabel('Format', { exact: true }).selectOption('mp3')
      check(await tab.locator('video').count() === 0, 'Format retained stale video')
      await tab.getByRole('button', { name: 'Prepare download' }).click()
      await tab.locator('.results audio').waitFor()
      await tab.locator('.results audio').evaluate(async element => { await element.play(); element.pause() })
      await tab.getByLabel('Encoding bitrate', { exact: true }).selectOption('128')
      check(await tab.locator('.results audio').count() === 0, 'Bitrate retained stale result')
      await input.fill('https://www.tiktok.com/@fixture/photo/456')
      check(await tab.getByRole('heading', { name: 'Controlled sample' }).count() === 0, 'URL retained old metadata')
      await tab.getByRole('button', { name: 'Analyze link', exact: true }).click()
      await tab.getByLabel('Photo number', { exact: true }).waitFor()
      await tab.getByRole('button', { name: 'Prepare download' }).click()
      await tab.locator('.results img').waitFor()
      const photoSave = tab.waitForEvent('download')
      await tab.getByRole('link', { name: 'Download', exact: true }).click()
      check(await (await photoSave).failure() === null, 'Photo download failed')
      await tab.getByLabel('Format', { exact: true }).selectOption('zip')
      await tab.getByRole('button', { name: 'Prepare download' }).click()
      await tab.getByRole('link', { name: 'Download', exact: true }).waitFor()
      const zipSave = tab.waitForEvent('download')
      await tab.getByRole('link', { name: 'Download', exact: true }).click()
      check(await (await zipSave).failure() === null, 'ZIP download failed')
      check(await tab.locator('.results video').count() === 0, 'ZIP rendered video')
      results.push({ profile: name, passed: true, providerRequests: 0, playback: true, seek: true, preparedDownloadReuse: true })
    } catch (error) {
      console.log(JSON.stringify({ profile: name, url: tab.url(), selects: await tab.locator('select').evaluateAll(items => items.map(item => ({ labels: [...item.labels].map(label => label.textContent), value: item.value }))) }))
      await tab.screenshot({ path: 'output/playwright/preview-failure.png', fullPage: true })
      throw error
    } finally { await context.close() }
  }
  return results
}
