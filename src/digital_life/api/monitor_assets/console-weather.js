function condition(code, day = true) {
  if (code === 0) return ['晴朗', day ? 'sun' : 'moon'];
  if (code === 1 || code === 2) return ['多云', 'cloud'];
  if (code === 3) return ['阴', 'cloud'];
  if (code === 45 || code === 48) return ['有雾', 'fog'];
  if ([51,53,55,56,57].includes(code)) return ['毛毛雨', 'rain'];
  if ([61,63,65,66,67].includes(code)) return ['有雨', 'rain'];
  if ([71,73,75,77,85,86].includes(code)) return ['有雪', 'snow'];
  if ([80,81,82].includes(code)) return ['阵雨', 'rain'];
  if ([95,96,99].includes(code)) return ['雷雨', 'thunder'];
  return ['暂无天气状况', 'cloud'];
}

const number = new Intl.NumberFormat('zh-CN', {maximumFractionDigits: 1});
const value = (reading, unit) => Number.isFinite(reading) ? number.format(reading) + unit : '—';

export function mountWeather({request, node, act, formatTime, overviewIcon}) {
  const get = id => document.getElementById('weather-' + id);
  const status = get('status'), place = get('place'), report = get('report');
  const device = get('device'), addresses = get('addresses');
  const shortcutIcon = document.querySelector('#weather-shortcut use');
  let pending, locationAttempted = false, locating = false, locationUnavailable = false;

  function draw(data) {
    report.hidden = !data.forecast;
    place.textContent = data.location?.label || '设备定位';
    device.textContent = data.mode === 'device' ? '更新设备定位' : '使用设备定位';
    if (!data.forecast) {
      get('brief').textContent = data.location ? '天气暂不可用' : '天气未设置';
      shortcutIcon.setAttribute('href', '#ov-cloud');
      status.textContent = data.location ? '暂时无法取得这个地点的天气。'
        : locating ? '正在获取设备定位…'
          : locationUnavailable ? '未能取得设备定位，可在下方手动设置地址。' : '等待设备定位，可在下方手动设置地址。';
      return;
    }
    const {current, days, timezone} = data.forecast;
    const [label, icon] = condition(current.weather_code, current.is_day !== 0);
    const emblem = node('span', '', 'weather-icon');
    emblem.append(overviewIcon(icon));
    const temperature = value(current.temperature_2m, ' °C');
    get('brief').textContent = `${label} · ${temperature}`;
    shortcutIcon.setAttribute('href', '#ov-' + icon);
    const text = node('div');
    text.append(node('strong', temperature), node('span', label));
    const metrics = node('dl', '', 'weather-metrics');
    for (const [name, reading] of [['体感', value(current.apparent_temperature, ' °C')],
      ['湿度', value(current.relative_humidity_2m, '%')], ['风速', value(current.wind_speed_10m, ' km/h')]]) {
      const metric = node('div');
      metric.append(node('dt', name), node('dd', reading));
      metrics.append(metric);
    }
    get('now').replaceChildren(emblem, text, metrics);
    get('days').replaceChildren(...days.map(({date, weather_code, temperature_2m_min, temperature_2m_max, precipitation_probability_max}, i) => {
      const [description, symbol] = condition(weather_code);
      const row = node('li');
      const day = node('time', i === 0 ? '今天' : i === 1 ? '明天' : formatTime(date + 'T12:00:00Z', 'UTC', {weekday: 'short'}));
      day.dateTime = date;
      row.append(day, overviewIcon(symbol), node('span', description),
        node('strong', `${value(temperature_2m_min, '°')} / ${value(temperature_2m_max, '°')}`),
        node('small', '降水 ' + value(precipitation_probability_max, '%')));
      return row;
    }));
    get('updated').textContent = `当地时间 ${current.time.replace('T', ' ')} · ${timezone}`;
    status.textContent = data.stale ? '暂时无法更新，显示上次取得的天气。' : '';
  }

  function refresh() {
    pending ??= request('/console/api/weather').then(data => {
      draw(data);
      if (data.mode === 'device' && !locationAttempted) void locate(Boolean(data.location));
    }).catch(() => { status.textContent = '天气暂时不可用。'; }).finally(() => { pending = undefined; });
    return pending;
  }

  async function locate(hasSavedLocation = false) {
    if (locating) return;
    locationAttempted = true;
    locating = true;
    if (!hasSavedLocation) status.textContent = '正在获取设备定位…';
    try {
      if (!navigator.geolocation) throw Error('unavailable');
      const {coords} = await new Promise((resolve, reject) => navigator.geolocation.getCurrentPosition(resolve, reject,
        {enableHighAccuracy: false, timeout: 8500, maximumAge: 300000}));
      await request('/console/api/weather/device', {method: 'PUT', body: {
        latitude: coords.latitude, longitude: coords.longitude, label: '',
      }});
      locationUnavailable = false;
      await pending;
      await refresh();
    } catch {
      locationUnavailable = true;
      if (!hasSavedLocation) status.textContent = '未能取得设备定位，可在下方手动设置地址。';
    } finally {
      locating = false;
    }
  }

  device.addEventListener('click', () => void act(async () => {
    if (device.textContent === '使用设备定位') {
      await request('/console/api/weather/address', {method: 'DELETE'});
      addresses.replaceChildren();
    }
    await locate();
    if (report.hidden) device.textContent = '更新设备定位';
  }, device));
  const search = get('search');
  search.addEventListener('submit', event => {
    event.preventDefault();
    void act(async () => {
      addresses.replaceChildren(node('p', '正在搜索地址…'));
      try {
        const {locations} = await request('/console/api/weather/search', {method: 'POST', body: {address: get('query').value}});
        addresses.replaceChildren(...(locations.length ? locations.map(location => {
          const choice = node('button', location.label);
          choice.type = 'button';
          choice.addEventListener('click', () => void act(async () => {
            await request('/console/api/weather/address', {method: 'PUT', body: location});
            addresses.replaceChildren();
            await pending;
            await refresh();
          }, choice));
          return choice;
        }) : [node('p', '没有找到这个地址。请补充道路、城市或国家。', 'subtle')]));
      } catch (error) {
        addresses.replaceChildren(node('p', error.message, 'subtle'));
      }
    }, search.querySelector('button'));
  });
  setInterval(() => { if (!document.hidden) void refresh(); }, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) void refresh(); });
  void refresh();
  return refresh;
}
