"use strict";
const form = document.querySelector('#console-login');
const notice = document.querySelector('#login-notice');
const errors = {
  authentication_required: '令牌不正确，请核对本机配置中的所有者令牌。',
  capability_required: '该账号没有此角色的管理权限。',
  console_origin_mismatch: '部署地址与配置的控制台地址不同。',
  console_origin_required: '远程访问需要配置控制台的 HTTPS 地址。',
};
form.addEventListener('submit', async event => {
  event.preventDefault();
  notice.hidden = true;
  event.submitter.disabled = true;
  const record = Object.fromEntries(new FormData(form));
  try {
    const response = await fetch('/console/api/session', {
      method: 'POST', mode: 'same-origin', redirect: 'error',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(record),
    });
    if (!response.ok) {
      const problem = await response.json();
      throw new Error(errors[problem.code] || '登录失败，请检查令牌和角色 ID。');
    }
    form.elements.token.value = '';
    location.replace('/console');
  } catch (error) {
    notice.textContent = error.message;
    notice.hidden = false;
  } finally {
    event.submitter.disabled = false;
  }
});
