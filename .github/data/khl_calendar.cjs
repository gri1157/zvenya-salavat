// Официальный календарь за игровую дату Уфы и протокол по номеру события КХЛ.
async function getCalendar(day) {
  const from = Date.parse(day + 'T00:00:00+05:00') / 1000;
  const query = new URLSearchParams({ 'q[start_at_gt_time_from_unixtime]': from,
    'q[start_at_lt_time_from_unixtime]': from + 86400, order_direction: 'asc' });
  return get('events_v2.json?' + query);
}

async function get(path) {
  const res = await fetch('https://khl.api.webcaster.pro/api/khl_mobile/' + path,
    { redirect: 'error', signal: AbortSignal.timeout(15000), headers: { 'Cache-Control': 'no-cache' } });
  if (!res.ok) throw Error('HTTP ' + res.status);
  return res.json();
}

module.exports = { getCalendar, getEvent: id => get('event_v2.json?id=' + id) };
