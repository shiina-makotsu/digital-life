export function mountDiary({request, node, formatTime}) {
  const el = id => document.getElementById(id);
  const date = el('diary-date');
  const article = el('diary-entry');
  const reading = el('diary-reading');
  const previous = el('diary-previous');
  const next = el('diary-next');
  let chosen = '', zone = 'UTC', lastEvent, pending, shown, screen, generation = 0;

  function draw(page) {
    screen = page;
    reading.hidden = !page.reading;
    if (page.reading) reading.textContent = `她正在翻阅 ${page.reading.diary_day}`;
    previous.disabled = !page.previous_day;
    next.disabled = !page.next_day;
    date.value = chosen || page.entry?.diary_day || '';
    const entry = page.entry;
    if (!entry) {
      article.replaceChildren(node('p', chosen ? '这一天还没有日记。' : '她还没写下第一篇日记。', 'subtle'));
      return;
    }
    const time = formatTime(entry.recorded_at, zone, {
      year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit',
    });
    const status = entry.finalized ? '已收笔' : '手记';
    article.replaceChildren(
      node('h3', entry.title),
      node('p', `${status} · 第 ${entry.diary_revision} 稿 · 保存于 ${time}`, 'subtle'),
      ...entry.sections.map(line => node('p', line, 'activity-text')),
    );
  }

  function refresh() {
    const sequence = ++generation;
    const marker = lastEvent;
    const path = chosen ? `/console/api/diary?day=${encodeURIComponent(chosen)}` : '/console/api/diary';
    pending = request(path).then(page => {
      if (sequence === generation) {
        shown = marker;
        draw(page);
      }
    }).catch(error => {
      if (sequence === generation) {
        article.replaceChildren(node('p', error.message, 'subtle'));
        shown = undefined;
      }
    }).finally(() => {
      if (sequence === generation) pending = undefined;
    });
  }

  function select(day) {
    chosen = day;
    refresh();
  }
  date.addEventListener('change', () => select(date.value));
  previous.addEventListener('click', () => select(screen.previous_day));
  next.addEventListener('click', () => select(screen.next_day));
  reading.addEventListener('click', () => select(screen.reading.diary_day));
  el('diary-latest').addEventListener('click', () => select(''));
  el('life-diary').hidden = false;

  return life => {
    lastEvent = `${life.state_revision}:${life.events.at(-1)?.event_id ?? ''}:${life.world_timezone}`;
    zone = life.world_timezone;
    if (!pending && lastEvent !== shown) refresh();
  };
}
