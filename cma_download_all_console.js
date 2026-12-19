// הרצה: לפתוח https://cmainfo.cma.gov.il/ ולהדביק ב-Console של כלי המפתחים (F12)
// מוריד את כל דוחות "נכס בודד" של השנה (כל התחומים והחברות) ושומר ZIP אחד בתיקיית ההורדות.
(async () => {
  const YEAR = 2026;
  const LIST_ONLY = false;   // true = רק ספירה, בלי להוריד
  const API = '/api/PublicReporting/';
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  const request = async (url, options = {}) => {
    const res = await fetch(url, { ...options, signal: AbortSignal.timeout(120000) });
    if (res.status === 403) throw new Error('403 מהשרת - עוצר, בלי לנסות לעקוף');
    return res;
  };

  // 1. רשימת הדוחות, רבעון אחר רבעון
  const byId = new Map();
  for (let q = 1; q <= 4; q++) {
    const res = await request(API + 'GetPublicReports', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        corporation: null, fromYear: YEAR, fromQuarter: q, toYear: YEAR, toQuarter: q,
        reportFromDate: null, reportToDate: null, investmentName: null,
        reportType: '', systemField: '', statusReport: 1
      })
    });
    if (!res.ok) throw new Error('GetPublicReports: HTTP ' + res.status);
    let rows;
    try { rows = await res.json(); } catch { throw new Error('התשובה אינה JSON - עוצר'); }
    if (rows.some(r => r.IsMaxRowsExceeded)) throw new Error(`רבעון ${q}: התוצאות נחתכו`);
    const found = rows.filter(r => (r.DocumentName || '').includes('נכס בודד'));
    found.forEach(r => byId.set(r.DocumentId, r));
    console.log(`רבעון ${q}: ${found.length} דוחות נכס בודד`);
    await sleep(1000);
  }
  const reports = [...byId.values()];
  if (!reports.length) throw new Error('לא נמצאו דוחות');
  console.log(`סה"כ ${reports.length} קבצים`);
  if (LIST_ONLY) {
    console.table(reports.map(r => ({ system: r.SystemName, company: r.ParentCorpName, period: r.ReportPeriodDesc })));
    return;
  }

  // 2. ZIP ללא דחיסה (xlsx כבר דחוס)
  const crcTable = Array.from({ length: 256 }, (_, n) => {
    for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
    return n >>> 0;
  });
  const crc32 = data => {
    let c = 0xffffffff;
    for (let i = 0; i < data.length; i++) c = crcTable[(c ^ data[i]) & 255] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  };
  const parts = [], central = [];
  let offset = 0;
  const header = (signature, size, fields) => {
    const view = new DataView(new ArrayBuffer(size));
    view.setUint32(0, signature, true);
    for (const [at, value, bytes] of fields) view[bytes === 2 ? 'setUint16' : 'setUint32'](at, value, true);
    return new Uint8Array(view.buffer);
  };
  const add = (path, data) => {
    const name = new TextEncoder().encode(path), crc = crc32(data), size = data.length;
    if (offset + size > 0xf0000000) throw new Error('ה-ZIP עובר את 4GB - יש לפצל את ההורדה');
    // 0x0800 = שמות קבצים ב-UTF-8 ; 0x0021 = תאריך 1980-01-01
    const local = header(0x04034b50, 30, [[4, 20, 2], [6, 0x0800, 2], [12, 0x21, 2], [14, crc, 4],
      [18, size, 4], [22, size, 4], [26, name.length, 2]]);
    const entry = header(0x02014b50, 46, [[4, 20, 2], [6, 20, 2], [8, 0x0800, 2], [14, 0x21, 2], [16, crc, 4],
      [20, size, 4], [24, size, 4], [28, name.length, 2], [42, offset, 4]]);
    parts.push(local, name, new Blob([data]));
    central.push(entry, name);
    offset += local.length + name.length + size;
  };

  // 3. הורדה
  const safe = s => String(s || 'לא ידוע').replace(/[\\/:*?"<>|\s]+/g, ' ').trim().slice(0, 60).replace(/[ .]+$/, '');
  const included = [], failed = [];
  for (const [i, r] of reports.entries()) {
    try {
      const res = await request(`${API}downloadFiles?IdDoc=${r.DocumentId}&extention=${r.fileExt}`);
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = new Uint8Array(await res.arrayBuffer());
      if (data[0] !== 0x50 || data[1] !== 0x4B) throw new Error('התוכן אינו מתחיל ב-PK');
      add(`${safe(r.SystemName)}/${safe(r.ReportPeriodDesc)}/${safe(r.ParentCorpName)}_${r.DocumentId}.${r.fileExt}`, data);
      included.push(r);
      console.log(`[${i + 1}/${reports.length}] ${(data.length / 1e6).toFixed(1)}MB ${r.ParentCorpName}`);
    } catch (e) {
      if (e.message.startsWith('403') || e.message.includes('ZIP')) throw e;
      failed.push({ id: r.DocumentId, company: r.ParentCorpName, error: e.message });
    }
    await sleep(1000);
  }

  // 4. שמירה
  add('manifest.json', new TextEncoder().encode(JSON.stringify({ included, failed }, null, 1)));
  const centralSize = central.reduce((s, p) => s + p.length, 0), count = central.length / 2;
  const end = header(0x06054b50, 22, [[8, count, 2], [10, count, 2], [12, centralSize, 4], [16, offset, 4]]);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([...parts, ...central, end], { type: 'application/zip' }));
  a.download = `neches_boded_${YEAR}.zip`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  console.log(`נשמרו ${included.length} קבצים ב-neches_boded_${YEAR}.zip, נכשלו ${failed.length}`);
  if (failed.length) console.table(failed);
})();
