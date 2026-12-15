const table = document.querySelector('#accounts');
const status = document.querySelector('#status');
const endpoint = document.querySelector('main').dataset.snapshots;
const states = {pending: 'در انتظار بررسی', online: 'متصل', offline: 'اتصال تأیید نشد', stale: 'نیاز به بررسی تازه'};
function money(value, currency) {
    return value == null ? '—' : value.toLocaleString('fa-IR', {minimumFractionDigits: 2}) + ' ' + currency;
}
async function refresh() {
    try {
        const response = await fetch(endpoint, {cache: 'no-store'});
        if (!response.ok) throw new Error('Request failed');
        const accounts = await response.json();
        table.replaceChildren();
        for (const account of accounts) {
            const row = table.insertRow();
            const state = account.state === 'connected' ? states.online : states[account.state];
            const checked = account.checked ? new Date(account.checked * 1000).toLocaleString('fa-IR') : '—';
            for (const text of [account.login, account.broker,
                account.diagnostic ? state + ' · ' + account.diagnostic : state,
                money(account.balance, account.currency), money(account.equity, account.currency), checked]) {
                row.insertCell().textContent = text;
            }
        }
        status.textContent = accounts.length ? '' : 'هنوز حسابی ثبت نشده است.';
    } catch {
        table.replaceChildren();
        status.textContent = 'خواندن وضعیت حساب‌ها ناموفق بود. دوباره بررسی می‌شود.';
    } finally {
        setTimeout(refresh, 5000);
    }
}
refresh();
