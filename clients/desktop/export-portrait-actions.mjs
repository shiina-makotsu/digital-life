// 从同一套桌宠帧定义导出供服务器使用的内置动作清单。
import {readFile, writeFile} from 'node:fs/promises'
import {runInNewContext} from 'node:vm'

const player = await readFile(new URL('room/pet.js', import.meta.url), 'utf8')
const motion = await readFile(new URL('room/motion-frames.js', import.meta.url), 'utf8')
const labels = {
  idle: '正面待机', walk: '走路', reading: '看书', writing: '写字', crafting: '做手工',
  computer: '用电脑', pouring: '倒茶', cooking: '做饭', drinking: '喝茶', eating: '吃东西',
  sleeping: '睡觉', phone: '玩手机', cleaning: '打扫', delivery: '拿外卖',
  bed_sleep: '侧躺睡觉', bed_phone: '躺床玩手机',
  bed_raise: '撑起上身', bed_sitting: '坐到床沿', bed_pushing: '双脚落地', bed_upright: '站起身',
  wash_brush: '刷牙', wash_rinse: '漱口', wash_face: '洗脸', wash_dry: '用毛巾擦脸',
  bed_desk_computer: '卧室里用电脑', bed_desk_eating: '卧室里用餐',
  bed_desk_drinking: '卧室里喝水', bed_desk_reading: '卧室里看书', bed_desk_writing: '卧室里写字',
}
const data = runInNewContext(motion + player + `
  JSON.stringify([...petClips].map(([id]) => {
    const clip = smoothPetClips[id]
    let time = 0
    let previous = 0
    const durations = clip.frameDurations.map(ms => {
      time += ms
      const boundary = Math.round(time / 10) * 10
      const delay = boundary - previous
      previous = boundary
      return delay
    })
    return {id, name: everydayMotions.get(id) || labels[id], asset: clip.asset, grid: clip.grid,
      first: 0, durations}
  }), null, 2) + '\\n'
`, {labels})
const output = new URL('../../src/digital_life/api/monitor_assets/makotsu-actions.json', import.meta.url)
if (process.argv.includes('--check')) {
  const current = await readFile(output, 'utf8')
  if (current.replace(/\r\n/g, '\n') !== data) throw Error('Update the built-in portrait actions manifest')
} else {
  await writeFile(output, data)
}
