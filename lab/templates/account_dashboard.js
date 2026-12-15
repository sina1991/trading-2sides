const table = document.querySelector('#accounts');
const status = document.querySelector('#status');
const endpoint = document.querySelector('main').dataset.snapshots;
const dialog = document.querySelector('#account-details');
const fields = document.querySelector('#account-fields');
const removal = document.querySelector('#remove-account');
document.querySelector('#close-details').addEventListener('click', () => dialog.close());
removal.addEventListener('submit', event => {
    if (!window.confirm('این حساب از داشبورد حذف شود؟')) event.preventDefault();
});
const states = {pending: 'در انتظار بررسی', online: 'متصل', offline: 'اتصال تأیید نشد', stale: 'نیاز به بررسی تازه'};
function money(value, currency) {
    return value == null ? '—' : value.toLocaleString('fa-IR', {minimumFractionDigits: 2}) + ' ' + currency;
}
function accountValues(account) {
    const state = account.state === 'connected' ? states.online : states[account.state];
    return [
        account.login, account.broker,
        account.diagnostic ? state + ' · ' + account.diagnostic : state,
        money(account.balance, account.currency), money(account.equity, account.currency),
        account.checked ? new Date(account.checked * 1000).toLocaleString('fa-IR') : '—',
    ];
}
function showDetails(account) {
    const labels = ['حساب', 'بروکر', 'وضعیت', 'موجودی', 'اکوییتی', 'آخرین بررسی'];
    const values = accountValues(account);
    fields.replaceChildren();
    for (const [index, label] of labels.entries()) {
        const term = document.createElement('dt');
        const detail = document.createElement('dd');
        term.textContent = label;
        detail.textContent = values[index];
        fields.append(term, detail);
    }
    removal.action = removal.dataset.action.replace('/0/remove', '/' + account.id + '/remove');
    removal.elements.login.value = account.login;
    removal.elements.broker.value = account.broker;
    dialog.showModal();
}
async function refresh() {
    try {
        const response = await fetch(endpoint, {cache: 'no-store'});
        if (!response.ok) throw new Error('Request failed');
        const accounts = await response.json();
        table.replaceChildren();
        for (const account of accounts) {
            const row = table.insertRow();
            for (const value of accountValues(account)) row.insertCell().textContent = value;
            const details = document.createElement('button');
            details.type = 'button';
            details.textContent = 'جزئیات';
            details.addEventListener('click', () => showDetails(account));
            row.insertCell().append(details);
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
