const table = document.querySelector('#accounts');
const status = document.querySelector('#status');
const endpoint = document.querySelector('main').dataset.snapshots;
const dialog = document.querySelector('#account-details');
const fields = document.querySelector('#account-fields');
const removal = document.querySelector('#remove-account');
const assignment = document.querySelector('#assign-terminal');
const terminalStatus = document.querySelector('#terminal-status');
const demoForm = document.querySelector('#enable-demo');
const demoStatus = document.querySelector('#demo-status');
demoForm?.addEventListener('submit', async event => {
    event.preventDefault();
    const button = demoForm.querySelector('button');
    const target = demoForm.action;
    button.disabled = true;
    demoStatus.textContent = 'در حال بررسی و فعال‌سازی معاملات الگوریتمی…';
    try {
        const response = await fetch(target, {
            method: 'POST',
            body: new URLSearchParams(new FormData(demoForm)),
        });
        const result = await response.json();
        if (demoForm.action === target) {
            demoStatus.textContent = result.enabled
                ? 'فعال بودن Algo Trading در MT5 تأیید شد.'
                : 'فعال‌سازی انجام نشد · ' + result.error;
        }
    } catch {
        if (demoForm.action === target) demoStatus.textContent = 'دریافت نتیجهٔ فعال‌سازی ناموفق بود.';
    } finally {
        button.disabled = false;
    }
});
let detailsRequest;
dialog.addEventListener('close', () => detailsRequest?.abort());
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
async function showDetails(account) {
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
    for (const [form, action] of [[removal, 'remove'], [assignment, 'terminal']]) {
        form.action = form.dataset.action.replace('/0/' + action, '/' + account.id + '/' + action);
        form.elements.login.value = account.login;
        form.elements.broker.value = account.broker;
    }
    if (demoForm) {
        demoForm.action = demoForm.dataset.action.replace('/0/enable-demo', '/' + account.id + '/enable-demo');
        demoStatus.textContent = '';
    }
    detailsRequest?.abort();
    detailsRequest = new AbortController();
    const {signal} = detailsRequest;
    const select = assignment.elements.terminal;
    const save = assignment.querySelector('button');
    save.disabled = true;
    select.replaceChildren(new Option('بدون ترمینال (آزاد کردن)', ''));
    terminalStatus.textContent = 'در حال دریافت فهرست ترمینال‌ها';
    dialog.showModal();
    try {
        const response = await fetch(document.querySelector('main').dataset.terminals, {signal});
        if (!response.ok) throw new Error('Request failed');
        const terminals = await response.json();
        if (signal.aborted) return;
        const available = terminals.filter(item => item.owner_id === null || item.owner_id === account.id);
        for (const item of available) {
            select.add(new Option(item.path, item.path, false, item.owner_id === account.id));
        }
        terminalStatus.textContent = available.length ? '' : 'ترمینال آزادی برای تخصیص وجود ندارد.';
        save.disabled = available.length === 0;
    } catch {
        if (!signal.aborted) terminalStatus.textContent = 'دریافت فهرست ترمینال‌ها ناموفق بود.';
    }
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
