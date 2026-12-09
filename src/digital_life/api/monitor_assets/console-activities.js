const fieldLabels = {
  application: '应用', object: '物件', result: '结果', device: '设备', action: '操作',
  product_id: '口味', destination: '去向', volume_ml: '饮用量（毫升）', day: '日期',
  sessions: '浏览次数', checkpoint_count: '草稿段数', coffee_stage: '咖啡进度',
  before: '操作前', after: '操作后', repair_attempted: '已尝试修复',
  phase: '步骤', completed: '已完成步骤', energy_before: '原体力', energy_after: '当前体力',
  frame: '游戏帧', hand_inputs: '操作次数', crash_count: '碰撞次数', hunger: '饥饿度', play_need: '玩耍需求',
};
const valueLabels = {
  open: '打开', phone: '手机', computer: '电脑', project_notebook: '项目笔记', notebook: '便签',
  reading_list: '阅读清单', calendar: '作息日历', noodle_bowl: '面碗', noodle_wrapper: '泡面包装',
  drained: '已沥水', broth_kept: '保留汤底', discarded: '丢弃', trash_bin: '垃圾桶',
  water_cup: '水杯', drank: '已喝完', toilet: '马桶', night_trip: '夜起', grounds: '磨好豆子',
  cup: '已冲煮', finished: '已喝完', healthy: '正常', degraded: '异常',
};
const phaseLabels = {opened: '打开', completed: '完成'};

export function mountActivityBrowser({request, node, activityName, activityStatuses, formatTime}) {
  const select = document.getElementById('activity-selection');
  const article = document.getElementById('activity-content');
  const more = document.getElementById('activity-more');
  let latest = [], older = [], selected = '', focused, zone = 'UTC', revision, rendered, page, detail;

  function draw(data) {
    const content = data.content;
    const items = [node('h3', content?.title || activityName(data.kind))];
    items.push(node('p', activityStatuses[data.status], 'subtle'));
    if (content?.sections?.length) {
      items.push(...content.sections.map(section => node('p', section, 'activity-text')));
    }
    if (data.result_summary && !content?.sections?.includes(data.result_summary)) {
      items.push(node('p', data.result_summary, 'activity-text'));
    }
    if (data.operations.length) {
      const operations = node('ol', '', 'activity-operations');
      for (const {phase, at, location, result} of data.operations) {
        const time = formatTime(at, zone, {hour: '2-digit', minute: '2-digit', second: '2-digit'});
        const row = node('li');
        const facts = Object.entries(result).filter(([key, value]) => key in fieldLabels && value !== null)
          .map(([key, value]) => `${fieldLabels[key]} ${valueLabels[value] ?? (typeof value === 'boolean' ? value ? '是' : '否' : value)}`);
        row.append(node('strong', [time, phaseLabels[phase] || phase, location].filter(Boolean).join(' · ')));
        if (facts.length) row.append(node('p', facts.join(' · ')));
        operations.append(row);
      }
      items.push(operations);
    } else if (!content && !data.result_summary) {
      items.push(node('p', data.status === 'running' ? '正在进行，完成后会显示结果。' : '暂无详细内容。', 'subtle'));
    }
    article.replaceChildren(...items);
  }

  async function refreshDetail() {
    const id = select.value;
    if (!id) {
      detail = undefined;
      return;
    }
    const item = [...latest, ...older].find(item => item.activity_id === id) ?? focused;
    const key = `${id}:${item?.status}:${revision}`;
    if (detail === key) return;
    detail = key;
    try {
      const result = await request('/console/api/activities/' + id);
      if (detail === key) draw(result);
    } catch (error) {
      if (detail === key) {
        article.replaceChildren(node('p', error.message, 'subtle'));
        detail = undefined;
      }
    }
  }

  function drawOptions() {
    const entries = [...new Map([...(focused ? [focused] : []), ...older, ...latest].map(row => [row.activity_id, row])).values()]
      .sort((a,b) => b.started_at.localeCompare(a.started_at) || b.activity_id.localeCompare(a.activity_id));
    const display = JSON.stringify(entries);
    if (display !== rendered) {
      rendered = display;
      select.replaceChildren(node('option', '当前或最近的活动'), ...entries.map(row => {
        const time = formatTime(row.started_at, zone, {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'});
        const option = node('option', [time, activityName(row.kind), activityStatuses[row.status]].filter(Boolean).join(' · '));
        option.value = row.activity_id;
        return option;
      }));
      select.options[0].value = entries[0]?.activity_id || '';
    }
    select.selectedIndex = selected ? entries.findIndex(row => row.activity_id === selected) + 1 : 0;
    select.disabled = !entries.length;
    if (!entries.length) article.replaceChildren(node('p', '暂无活动记录。', 'subtle'));
    void refreshDetail();
  }

  select.addEventListener('change', () => {
    selected = select.selectedIndex === 0 ? '' : select.value;
    if (selected) older = [...older.filter(row => row.activity_id !== selected), ...latest.filter(row => row.activity_id === selected)];
    void refreshDetail();
  });
  more.addEventListener('click', async () => {
    more.disabled = true;
    try {
      const before = page?.activities.at(-1) || latest.at(-1);
      if (!before) return;
      page = await request('/console/api/activities?before=' + before.activity_id);
      older = [...older, ...page.activities];
      more.hidden = !page.has_more;
      drawOptions();
    } catch (error) {
      article.replaceChildren(node('p', error.message, 'subtle'));
    } finally {
      more.disabled = false;
    }
  });
  let pending, seen;
  function refresh(life) {
    zone = life.world_timezone;
    const newest = life.events.at(-1)?.event_id;
    if ((seen !== undefined && seen === newest) || pending) return;
    pending = request('/console/api/activities').then(records => {
      seen = newest;
      latest = records.activities;
      more.hidden = !(page || records).has_more;
      revision = newest;
      drawOptions();
    }).catch(error => {
      if (!latest.length && !focused) article.replaceChildren(node('p', error.message, 'subtle'));
    }).finally(() => { pending = undefined; });
  }

  function show(activity) {
    focused = activity;
    selected = activity.activity_id;
    document.getElementById('activity-details').open = true;
    drawOptions();
    select.focus();
  }

  return {refresh, show};
}
