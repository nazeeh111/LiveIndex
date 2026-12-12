// Offline Tesseract backend. Python verifies both assets before invoking Node.
const fs = require('node:fs')
const path = require('node:path')
const dir = path.resolve(process.argv[2])
async function recognize() {
  const create = require(path.join(dir, 'tesseract-core-lstm.wasm.js'))
  const tess = await create({ printErr: (...args) => console.error(...args) })
  const api = new tess.TessBaseAPI()
  try {
    tess.FS.writeFile('eng.traineddata', fs.readFileSync(path.join(dir, 'eng.traineddata')))
    if (api.Init(null, 'eng') !== 0) throw new Error('Tesseract initialization failed')
    tess.FS.writeFile('/input', fs.readFileSync(0))
    api.SetImageFile()
    process.stdout.write(api.GetTSVText(0))
  } finally {
    api.End()
    tess.destroy(api)
  }
}
recognize().catch(error => { console.error(error.message); process.exitCode = 1 })
