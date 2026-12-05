"use strict";
(() => {
  const panel = document.querySelector('#storage-panel');
  const form = document.querySelector('#storage-move');
  const choose = document.querySelector('#storage-choose');
  const start = form.querySelector('button[type="submit"]');
  const current = document.querySelector('#storage-current');
  const program = document.querySelector('#storage-program');
  const result = document.querySelector('#storage-result');
  const errors = {
    storage_current_unavailable: '当前资料目录不可用。请确认保存资料的磁盘已连接。',
    storage_path_invalid: '请输入本机文件夹的完整路径，例如 D:\\数字生命资料。',
    storage_path_unchanged: '资料已经保存在这个文件夹。',
    storage_path_overlap: '请选择与当前资料和程序目录分开的文件夹。',
    storage_parent_missing: '上一级文件夹不存在。请先创建上一级文件夹，或选择其他位置。',
    storage_destination_not_empty: '目标已有文件。请选择一个空文件夹。',
    storage_path_unavailable: '无法访问这个路径。请确认磁盘已连接，并检查文件夹权限。',
    storage_move_pending: '程序正在迁移资料，完成后会重新打开控制台。',
    storage_picker_open: '文件夹选择窗口已打开。',
    storage_picker_unavailable: '无法打开系统选择窗口。你可以直接输入完整路径。',
    storage_database_running: '旧数据库尚未完全关闭，请重新发起迁移。',
    storage_database_unreadable: '新位置的数据库或目录权限未通过检查。请选择其他本机目录。',
    storage_link_unsupported: '资料目录中含有链接或虚拟文件，无法完整复制。',
    storage_copy_invalid: '复制后的文件校验失败，请检查目标磁盘。',
    storage_move_failed: '无法完成迁移，请检查目标磁盘空间和目录权限。',
  };
  const show = (message, error = false) => {
    result.hidden = false;
    result.dataset.tone = error ? 'error' : '';
    result.textContent = message;
  };
  const lock = locked => {
    choose.disabled = start.disabled = form.elements.path.disabled = locked;
  };
  async function call(action, body) {
    const response = await fetch('/console/api/storage/' + action, {
      method: 'POST', mode: 'same-origin', cache: 'no-store',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body || {}),
    });
    const payload = await response.json();
    if (!response.ok) throw Error(errors[payload.code] || '无法读取本机资料设置，请重新打开控制台。');
    return payload;
  }
  const migrating = () => show(errors.storage_move_pending);
  choose.addEventListener('click', async () => {
    lock(true);
    show('请在系统窗口中选择文件夹。');
    try {
      const {path} = await call('choose');
      if (path) form.elements.path.value = path;
      result.hidden = true;
    } catch (error) {
      show(error.message, true);
    } finally {
      lock(false);
    }
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const path = form.elements.path.value.trim();
    if (!path || !window.confirm(`迁移至 ${path}？\n\n程序会暂时退出，迁移结束后自动重新打开控制台。`)) return;
    lock(true);
    try {
      await call('move', {path});
      migrating();
    } catch (error) {
      show(error.message, true);
      lock(false);
    }
  });
  void (async () => {
    if (!await window.consoleSession) return;
    lock(true);
    panel.hidden = false;
    try {
      const {directory, program_directory, move} = await call('status');
      current.value = directory;
      program.value = program_directory;
      if (move?.status === 'pending') {
        migrating();
        return;
      }
      if (move?.status === 'done') show(`已迁移。原资料备份在 ${move.source}`);
      if (move?.status === 'failed') show(`仍在使用原资料。${errors[move.error] || errors.storage_move_failed}`, true);
      lock(false);
    } catch (error) {
      show(error.message, true);
    }
  })();
})();
