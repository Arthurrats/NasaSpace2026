function cell(value) {
  if (value == null) return '';
  if (typeof value === 'number') return String(value).replace('.', ',');
  const text = String(value);
  return /[;\r\n"]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text;
}

export function csvText(rows) {
  return '\ufeff' + rows.map(row => row.map(cell).join(';')).join('\r\n') + '\r\n';
}

function filterColumns({ country, sensor, bounds }) {
  return [country, sensor, ...(bounds?.flat() ?? [null, null, null, null])];
}

const filterHeaders = ['pais', 'sensor', 'oeste', 'sul', 'leste', 'norte'];

export function calendarCsv(days, filter) {
  const context = filterColumns(filter);
  return csvText([
    ['data_utc', 'focos_detectados', 'frp_mw', 'acima_do_padrao', ...filterHeaders],
    ...days.map(day => [day.date, day.detections, day.frp_mw, day.unusual ? 'sim' : 'nao', ...context]),
  ]);
}

export function downloadCsv(filename, text) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
