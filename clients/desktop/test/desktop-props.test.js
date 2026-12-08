import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

const source = readFileSync(new URL('../room/desktop-props.js', import.meta.url), 'utf8')
const { desktopPropRequest, desktopBedPoseAt } = vm.runInNewContext(
  source + '\n;({desktopPropRequest,desktopBedPoseAt})',
  {objectClamp:value=>Math.max(0,Math.min(1,value))},
)

test('桌宠为不同活动选择对应道具组，停下的活动不继续占用道具', () => {
  const desktop = {environment:'desktop', sleep_phase:'awake'}
  for (const [kind, group] of [
    ['drink_water','water'], ['drink_coffee','coffee'], ['brew_coffee','coffee'],
    ['draft','work'], ['use_computer','work'], ['eat_meal','meal'], ['prepare_noodles','meal'],
    ['eat_noodles','meal'], ['read','desk'], ['use_phone','phone'], ['wash_up','wash'],
    ['write_diary','work'], ['read_diary','desk'],
  ]) {
    const activity = {kind,status:'running'}
    assert.equal(desktopPropRequest({...desktop,activity},'idle','coat')?.group,group)
    assert.equal(desktopPropRequest({...desktop,activity:{...activity,status:'completed'}},'idle','coat'),null)
  }
  const draft = {kind:'draft', status:'running'}
  const boiling = {background:['boil_water']}
  assert.equal(desktopPropRequest({...desktop,...boiling,activity:draft},'idle','coat')?.spareKettle,true)
  assert.equal(desktopPropRequest({...desktop,...boiling},'idle','coat')?.group,'kettle')
  assert.equal(desktopPropRequest({...desktop,environment:'scenes',activity:draft},'idle','coat'),null)
})

test('躺下和趴下使用床，热天睡觉只用床和枕头', () => {
  const asleep = {environment:'desktop', sleep_phase:'sleeping'}
  const cool = desktopPropRequest({...asleep,desktop_temperature_c:23.9},'idle','pajamas',{phase:'rest'})
  const hot = desktopPropRequest({...asleep,desktop_temperature_c:24},'idle','underwear',{phase:'lie_down'})
  assert.equal(cool.group,'bed')
  assert.equal(cool.cover,true)
  assert.equal(hot.group,'bed')
  assert.equal(hot.cover,false)
  assert.equal(desktopBedPoseAt(cool,0),0)
  assert.equal(desktopBedPoseAt(hot,0),1)
  assert.ok(desktopBedPoseAt(hot,1300)>0 && desktopBedPoseAt(hot,1300)<1)
  assert.equal(desktopBedPoseAt(hot,3200),0)
  const awake = {...asleep,sleep_phase:'awake'}
  assert.equal(desktopPropRequest(awake,'prone_rest','coat')?.group,'bed')
  assert.equal(desktopPropRequest(awake,'side_lying','coat')?.group,'bed')
})
