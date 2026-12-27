// Developer check: build the standalone page, then run with Playwright and Chrome.
const {chromium} = require('playwright')
const {execFileSync} = require('node:child_process')
const {pathToFileURL} = require('node:url')
const assert = require('node:assert/strict')
const path = require('node:path')

async function main(){
  const root = path.resolve(__dirname, '..')
  const expected = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-c', `
import json
from lab import live_damage as hud
rows=[]
for a,b,skill in [(3001,3003,7020360),(3001,3003,7030170),(3003,3001,7040430)]:
    profile=hud.skill_math(skill,a,b)
    atk,defense=hud._PANEL_KEYS[profile['kind']]
    damages=[]
    for pick,other in [(min,max),(max,min)]:
        x=pick(hud.panel_values({'petBaseId':a},atk)[0])
        y=other(hud.panel_values({'petBaseId':b},defense)[0])
        damages.append(hud.arena_documented_damage60(x,y,profile['power'],profile['combined'])['nominal_damage']*profile['hits'])
    rows.append(damages)
print(json.dumps(rows))
`], {cwd:root}))
  const browser = await chromium.launch({channel:'chrome'})
  try {
    const page = await browser.newPage()
    const requests=[]
    page.on('request',r=>{if(/^https?:/.test(r.url()))requests.push(r.url())})
    await page.goto(pathToFileURL(path.join(root,'artifacts/洛克直播伤害估计器.html')).href)
    const actual = await page.evaluate(()=>{
      $('pet0').value='喵喵';$('pet1').value='火花';$('move1').value='炎打'
      return ['抓挠','荆棘爪','炎打'].map((name,j)=>{
        $('move0').value=name
        const r=estimate(j===2?1:0)
        return [r.low,r.high]
      })
    })
    assert.deepEqual(actual,expected)
    await page.fill('#move0','抓挠')
    await page.fill('#loss0',String(expected[0][0]))
    await page.click('#add0')
    assert.equal(await page.textContent('#out0'),expected[0][0]+' 伤害')
    await page.click('#undo')
    assert.match(await page.textContent('#out0'),/–/)
    await page.click('#reset')
    await page.evaluate(()=>{
      const frame=document.createElement('canvas')
      frame.width=400;frame.height=128
      const pen=frame.getContext('2d')
      function draw(){
        pen.fillStyle='white';pen.fillRect(0,0,400,128)
        pen.fillStyle='black';pen.font='44px PingFang SC'
        pen.fillText('火花',10,48);pen.fillText('水蓝蓝',210,48);pen.fillText('抓挠',10,112)
      }
      draw()
      navigator.mediaDevices.getDisplayMedia=async()=>{
        const stream=frame.captureStream(5)
        requestAnimationFrame(draw)
        return stream
      }
    })
    await page.click('#share')
    await page.waitForFunction(()=>worker && !canvas.hidden)
    await page.evaluate(()=>{boxes={pet0:[0,0,.5,.5],pet1:[.5,0,.5,.5],move0:[0,.5,.5,.5]}})
    await page.waitForFunction(()=>$('pet0').value==='火花' && $('pet1').value==='水蓝蓝' && $('move0').value==='抓挠')
    await page.click('#stop')
    assert.deepEqual(requests,[])
    console.log('HUD parity, calibration, offline screen recognition passed',actual)
  } finally {await browser.close()}
}
main().catch(error=>{console.error(error);process.exitCode=1})
