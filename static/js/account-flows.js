// Phone verification and recovery share a server-bound, expiring challenge.
let phoneChallenge = null;
let phonePurpose = 'reset';
let phoneBusy = false;
let phoneTimer = null;
let phoneExpiry = 0;
let resendAt = 0;
const PHONE_CHALLENGE_STORAGE_KEY = 'mirass.phoneChallenge';

function savePhoneChallenge(stage = 'code', phone = '') {
  if (!phoneChallenge) return;
  sessionStorage.setItem(PHONE_CHALLENGE_STORAGE_KEY, JSON.stringify({
    challengeId: phoneChallenge, purpose: phonePurpose, phone, stage
  }));
}

function clearSavedPhoneChallenge() {
  sessionStorage.removeItem(PHONE_CHALLENGE_STORAGE_KEY);
}

function phoneError(message = '') {
  const element = document.getElementById('phoneAuthError');
  if (!element) return;

  element.textContent = message;
  element.classList.toggle('hidden', !message);
  element.classList.remove('auth-success');
}

function updateAuthProgress(step) {
  const steps = [...document.querySelectorAll('[data-auth-step]')];

  const order = phonePurpose === 'phone'
    ? ['request', 'code']
    : ['request', 'code', 'reset'];

  steps.forEach(element => {
    const key = element.dataset.authStep;
    const index = order.indexOf(key);
    const current = key === step;

    element.hidden = index === -1;
    element.classList.toggle('is-active', current);
    element.classList.toggle(
      'is-complete',
      index !== -1 && index < order.indexOf(step)
    );

    if (current) {
      element.setAttribute('aria-current', 'step');
    } else {
      element.removeAttribute('aria-current');
    }
  });
}

function showPhoneStep(step) {
  for (const [id, value] of [
    ['phoneRequestForm', 'request'],
    ['phoneCodeForm', 'code'],
    ['resetPasswordForm', 'reset']
  ]) {
    document.getElementById(id).classList.toggle('hidden', value !== step);
  }

  updateAuthProgress(step);
  phoneError();
}

function openPhoneFlow(purpose) {
  if (phoneBusy) return;
  phonePurpose = purpose;
  phoneChallenge = null;
  clearSavedPhoneChallenge();
  clearInterval(phoneTimer);
  showPhoneStep('request');
  document.getElementById('phoneAuthTitle').textContent = purpose === 'phone' ? 'تأیید شماره موبایل' : 'بازیابی رمز عبور';
  document.getElementById('phoneAuthSubtitle').textContent = purpose === 'phone'
    ? 'شمارهٔ جدید را وارد کنید تا با کد تأیید به حسابتان متصل شود.' : 'شمارهٔ تأییدشدهٔ حساب خود را وارد کنید.';
  document.getElementById('phoneAuthSubtitle').removeAttribute('dir');
    phoneError();
  document.getElementById('recoveryPhone').value = purpose === 'phone' ? currentProfile?.phone || '' : '';
  showPage('phoneAuth');
  document.getElementById('recoveryPhone').focus();
}

function updateOtpTimer() {
  const seconds = Math.max(0, Math.ceil((resendAt - Date.now()) / 1000));
  document.getElementById('resendCodeButton').disabled = seconds > 0 || phoneBusy;
  document.getElementById('resendCodeButton').textContent = seconds
    ? `ارسال مجدد کد تا ${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}` : 'ارسال مجدد کد';
  document.getElementById('verifyCodeButton').disabled = phoneBusy;
}

function showOtpChallenge(data) {
  phoneChallenge = data.challenge_id;
  phonePurpose = data.purpose;
  savePhoneChallenge('code', data.phone);
  showPhoneStep('code');
 document.getElementById('phoneAuthTitle').textContent =
  phonePurpose === 'reset'
    ? 'کد بازیابی رمز عبور'
    : 'تأیید شماره موبایل';

document.getElementById('phoneAuthSubtitle').textContent =
  `کد تأیید ارسال‌شده به ${data.phone}`;
  document.getElementById('phoneAuthSubtitle').dir = 'ltr';
  document.querySelectorAll('[data-otp-digit]').forEach(input => input.value = '');
  resendAt = Date.now() + 120000; // Display a fixed two-minute demo countdown.
  clearInterval(phoneTimer);
  updateOtpTimer();
  phoneTimer = setInterval(updateOtpTimer, 1000);
  showPage('phoneAuth');
  document.querySelector('[data-otp-digit]').focus();
}

async function withPhoneBusy(buttonId, action) {
  if (phoneBusy) return;
  phoneBusy = true;
  const button = document.getElementById(buttonId);
  button.disabled = true;
  phoneError();
  try {
    await authReady;
    if (!csrfToken) await refreshAccount();
    await action();
  } catch (error) { phoneError(error.message); }
  finally {
    phoneBusy = false;
    button.disabled = false;
    if (phoneChallenge && !document.getElementById('phoneCodeForm').classList.contains('hidden')) updateOtpTimer();
  }
}

async function requestPhoneCode(event) {
  event?.preventDefault();
  await withPhoneBusy('requestCodeButton', async () => {
    const data = await accountRequest('otp/request', 'POST', {
      purpose: phonePurpose, phone: document.getElementById('recoveryPhone').value
    });
    showOtpChallenge(data);
  });
}

async function resendPhoneCode() {
  await withPhoneBusy('resendCodeButton', async () => {
    const data = await accountRequest('otp/resend', 'POST', { challenge_id: phoneChallenge });
    showOtpChallenge(data);
  });
}

async function verifyPhoneCode(event) {
  event?.preventDefault();
  await withPhoneBusy('verifyCodeButton', async () => {
    const code = [...document.querySelectorAll('[data-otp-digit]')].map(input => input.value).join('');
    if (!/^\d{6}$/.test(code)) throw new Error('کد ۶ رقمی را کامل وارد کنید.');
    const data = await accountRequest('otp/verify', 'POST', { challenge_id: phoneChallenge, code });
    clearInterval(phoneTimer);
    if (data.registration_verified) {
      phoneChallenge = null;
      clearSavedPhoneChallenge();
      phoneError('شماره موبایل با موفقیت تأیید شد.');
      document.getElementById('phoneAuthError').classList.add('auth-success');
      await new Promise(resolve => setTimeout(resolve, 1000));
      setAuthMode(false);
      document.getElementById('username').value = '';
      document.getElementById('password').value = '';
      document.getElementById('registerConfirm').value = '';
      document.getElementById('registerName').value = '';
      document.getElementById('registerPhone').value = '';
      showPage('login');
      document.getElementById('username').focus();
      return;
    }
    if (data.reset_ready) {
      savePhoneChallenge('reset', document.getElementById('phoneAuthSubtitle').textContent);
      showPhoneStep('reset');
      document.getElementById('phoneAuthTitle').textContent = 'رمز عبور جدید';
      document.getElementById('resetPassword').value = '';
      document.getElementById('resetConfirm').value = '';
      document.getElementById('resetPassword').focus();
    } else {
      phoneChallenge = null;
      clearSavedPhoneChallenge();
      applyAccount(data.user);
      cancelProfileEdit();
      showPage('profile');
    }
  });
}

async function submitPasswordReset(event) {
  event?.preventDefault();
  const password = document.getElementById('resetPassword').value;
  const confirmation = document.getElementById('resetConfirm').value;
  if (/[^A-Za-z0-9!@#$%^&*()_+\-=.?]/.test(password) || /[^A-Za-z0-9!@#$%^&*()_+\-=.?]/.test(confirmation)) {
    updatePasswordFeedback();
    return;
  }
  await withPhoneBusy('resetPasswordButton', async () => {
    const data = await accountRequest('password/reset', 'POST', {
      challenge_id: phoneChallenge,
      password,
      confirmation
    });
    phoneChallenge = null;
    clearSavedPhoneChallenge();
    applyAccount(null);
    setAuthMode(false);
    document.getElementById('password').value = '';
    document.getElementById('resetPasswordForm').reset();
    updatePasswordFeedback();
    showPage('login');
    const notice = document.getElementById('loginError');
    document.getElementById('loginErrorMessage').textContent = 'رمز عبور تغییر کرد؛ با رمز جدید وارد شوید.';
    document.getElementById('loginNoticeIcon').className = 'fa-solid fa-circle-check';
    notice.classList.add('is-success');
    notice.classList.remove('hidden');
  });
}

function leavePhoneFlow() {
  if (phoneBusy) return;
  clearInterval(phoneTimer);
  phoneChallenge = null;
  clearSavedPhoneChallenge();
  document.querySelectorAll('[data-otp-digit]').forEach(input => input.value = '');
  document.getElementById('resetPasswordForm').reset();
  showPage(currentProfile ? 'profile' : 'login');
}

// Normalize Persian/Arabic digits and reject text in phone and OTP fields.
document.addEventListener('beforeinput', event => {
  if (event.target.id === 'registerName' && /[0-9۰-۹٠-٩]/.test(event.data || '')) {
    event.preventDefault();
    document.getElementById('registerNameFeedback')?.classList.remove('hidden');
    event.target.setAttribute('aria-invalid', 'true');
    return;
  }
  if (!event.target.matches('[data-digits-only], [data-otp-digit]') || !event.data) return;
  if (/\D/.test(normalizePriceDigits(event.data))) {
    event.preventDefault();
    event.target.setCustomValidity('فقط عدد وارد کنید.');
    event.target.reportValidity();
  }
});
document.addEventListener('input', event => {
  const input = event.target;
  if (input.id === 'registerName') {
    const hadDigits = /[0-9۰-۹٠-٩]/.test(input.value);
    input.value = input.value.replace(/[0-9۰-۹٠-٩]/g, '');
    const feedback = document.getElementById('registerNameFeedback');
    feedback?.classList.toggle('hidden', !hadDigits);
    input.setAttribute('aria-invalid', String(hadDigits));
  }
  if (!input.matches('[data-digits-only], [data-otp-digit]')) return;
  input.setCustomValidity('');
  const digits = normalizePriceDigits(input.value).replace(/\D/g, '');
  if (input.matches('[data-digits-only]')) {
    input.value = digits.slice(0, 11);
    if (input.id === 'registerPhone') {
      const invalidPrefix = input.value.length > 0 && input.value[0] !== '0'
        || input.value.length >= 2 && !input.value.startsWith('09');
      document.getElementById('registerPhoneFeedback')?.classList.toggle('hidden', !invalidPrefix);
      input.setAttribute('aria-invalid', String(invalidPrefix));
    }
    return;
  }
  const inputs = [...document.querySelectorAll('[data-otp-digit]')];
  const start = inputs.indexOf(input);
  if (digits.length > 1) {
    [...digits.slice(0, 6 - start)].forEach((digit, index) => inputs[start + index].value = digit);
    inputs[Math.min(5, start + digits.length)].focus();
  } else {
    input.value = digits;
    if (digits && start < 5) inputs[start + 1].focus();
  }
});
document.addEventListener('paste', event => {
  if (event.target.id === 'registerName') {
    const pasted = event.clipboardData.getData('text');
    if (/[0-9۰-۹٠-٩]/.test(pasted)) {
      event.preventDefault();
      document.getElementById('registerNameFeedback')?.classList.remove('hidden');
      event.target.setAttribute('aria-invalid', 'true');
    }
    return;
  }
  if (!event.target.matches('[data-otp-digit]')) return;
  event.preventDefault();
  const digits = normalizePriceDigits(event.clipboardData.getData('text')).replace(/\D/g, '').slice(0, 6);
  const inputs = [...document.querySelectorAll('[data-otp-digit]')];
  const start = digits.length === 6 ? 0 : inputs.indexOf(event.target);
  [...digits.slice(0, 6 - start)].forEach((digit, index) => { inputs[start + index].value = digit; inputs[start + index].setCustomValidity(''); });
  inputs[Math.min(5, start + digits.length)].focus();
});
document.addEventListener('keydown', event => {
  if (event.target.matches('[data-otp-digit]')) {
    const inputs = [...document.querySelectorAll('[data-otp-digit]')];
    const index = inputs.indexOf(event.target);
    if (event.key === 'Backspace' && !event.target.value && index > 0) inputs[index - 1].focus();
    if (event.key === 'ArrowLeft' && index > 0) { event.preventDefault(); inputs[index - 1].focus(); }
    if (event.key === 'ArrowRight' && index < 5) { event.preventDefault(); inputs[index + 1].focus(); }
  }
  if (event.key === 'Enter' && event.target.matches('#registerPhone, #registerName, #registerConfirm')) {
    event.preventDefault(); handleLogin();
  }
});

let avatarBusy = false;
async function uploadProfileAvatar(input) {
  const file = input.files[0];
  if (!file || avatarBusy) return;
  const status = document.getElementById('avatarStatus');
  const showAvatarStatus = (message, isError = false) => {
    status.textContent = message;
    status.classList.remove('hidden');
    status.classList.toggle('text-red-300', isError);
    status.classList.toggle('text-neutral-200', !isError);
  };
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    showAvatarStatus('فقط فایل‌های JPEG، PNG یا WebP قابل انتخاب هستند.', true);
    input.value = '';
    return;
  }
  if (file.size > 3 * 1024 * 1024) {
    showAvatarStatus('حجم عکس نباید بیشتر از ۳ مگابایت باشد.', true);
    input.value = '';
    return;
  }
  avatarBusy = true;
  input.disabled = true;
  const previewUrl = URL.createObjectURL(file);
  const preview = document.getElementById('profileAvatar');
  const placeholder = document.getElementById('avatarPlaceholder');
  preview.src = previewUrl;
  preview.classList.remove('hidden');
  placeholder.classList.add('hidden');
  showAvatarStatus('پیش‌نمایش عکس؛ در حال ذخیره امن…');
  try {
    const body = new FormData(); body.append('image', file);
    const data = await accountRequest('avatar', 'POST', body);
    applyAccount(data.user);
    showAvatarStatus('عکس پروفایل با موفقیت ذخیره شد.');
    window.clearTimeout(window.avatarStatusTimer);
    window.avatarStatusTimer = window.setTimeout(() => status.classList.add('hidden'), 3000);
  } catch (error) {
    applyAccount(currentProfile);
    showAvatarStatus(error.message || 'ذخیره عکس انجام نشد.', true);
  } finally {
    URL.revokeObjectURL(previewUrl);
    avatarBusy = false;
    input.disabled = !document.querySelector('.profile-avatar')?.classList.contains('is-editing');
    input.value = '';
  }
}

async function removeProfileAvatar() {
  if (avatarBusy) return;
  avatarBusy = true;
  const avatarBox = document.querySelector('.profile-avatar');
  const trashButton = document.getElementById('removeAvatar');
  avatarBox?.classList.add('avatar-deleting');
  trashButton?.classList.add('is-opening');
  await new Promise(resolve => window.setTimeout(resolve, 1450));
  try {
    const data = await accountRequest('avatar', 'DELETE');
    applyAccount(data.user);
    const status = document.getElementById('avatarStatus');
    status.textContent = 'عکس پروفایل حذف شد.';
    status.classList.remove('hidden', 'text-red-300');
    status.classList.add('text-neutral-200');
    window.clearTimeout(window.avatarStatusTimer);
    window.avatarStatusTimer = window.setTimeout(() => status.classList.add('hidden'), 3000);
  } catch (error) {
    const status = document.getElementById('avatarStatus');
    status.textContent = error.message;
    status.classList.remove('hidden', 'text-neutral-200');
    status.classList.add('text-red-300');
  }
  finally {
    avatarBusy = false;
    avatarBox?.classList.remove('avatar-deleting');
    trashButton?.classList.remove('is-opening');
  }
}

const PASSWORD_ALLOWED_PATTERN = /^[A-Za-z0-9!@#$%^&*()_+\-=.?]*$/;

function updatePasswordFeedback() {
  for (const [inputId, feedbackId] of [
    ['resetPassword', 'resetPasswordFeedback'],
    ['resetConfirm', 'resetConfirmFeedback']
  ]) {
    const input = document.getElementById(inputId);
    const feedback = document.getElementById(feedbackId);
    if (!input || !feedback) continue;
    const invalid = !PASSWORD_ALLOWED_PATTERN.test(input.value);
    feedback.classList.toggle('hidden', !invalid);
    input.setAttribute('aria-invalid', String(invalid));
  }
}

function updateRegistrationPasswordFeedback() {
  const registrationVisible = !document.getElementById('registerConfirmField')?.classList.contains('hidden');
  for (const [inputId, feedbackId] of [
    ['password', 'registerPasswordFeedback'],
    ['registerConfirm', 'registerConfirmFeedback']
  ]) {
    const input = document.getElementById(inputId);
    const feedback = document.getElementById(feedbackId);
    if (!input || !feedback) continue;
    const invalid = registrationVisible && !PASSWORD_ALLOWED_PATTERN.test(input.value);
    feedback.classList.toggle('hidden', !invalid);
    input.setAttribute('aria-invalid', String(invalid));
  }
}

const USERNAME_ALLOWED_PATTERN = /^[A-Za-z0-9_]*$/;
const AUTH_TEXT_INPUTS = '#username';
const AUTH_PASSWORD_INPUTS = '#password, #registerConfirm, #resetPassword, #resetConfirm';

function showAuthInputFeedback(input) {
  if (input.id === 'username') {
    const feedback = document.getElementById('usernameFeedback');
    feedback?.classList.remove('hidden');
    input.setAttribute('aria-invalid', 'true');
    return;
  }
  const feedbackId = input.id === 'resetPassword' ? 'resetPasswordFeedback'
    : input.id === 'resetConfirm' ? 'resetConfirmFeedback'
    : input.id === 'registerConfirm' ? 'registerConfirmFeedback' : 'registerPasswordFeedback';
  document.getElementById(feedbackId)?.classList.remove('hidden');
  input.setAttribute('aria-invalid', 'true');
}

function updateUsernameFeedback() {
  const input = document.getElementById('username');
  const feedback = document.getElementById('usernameFeedback');
  if (!input || !feedback) return;
  const invalid = !USERNAME_ALLOWED_PATTERN.test(input.value);
  feedback.classList.toggle('hidden', !invalid);
  input.setAttribute('aria-invalid', String(invalid));
}

// Block disallowed characters before insertion (typing, IME and drop), and
// sanitize as a fallback for browsers/input methods that bypass beforeinput.
document.addEventListener('beforeinput', event => {
  const input = event.target;
  if (input.id === 'registerName' && /[0-9۰-۹٠-٩]/.test(event.data || '')) {
    event.preventDefault();
    return;
  }
  if (!input.matches(`${AUTH_TEXT_INPUTS}, ${AUTH_PASSWORD_INPUTS}`) || !event.data) return;
  const allowed = input.matches(AUTH_TEXT_INPUTS) ? /^[A-Za-z0-9_]+$/ : /^[A-Za-z0-9!@#$%^&*()_+=.?-]+$/;
  if (!allowed.test(event.data)) {
    event.preventDefault();
    showAuthInputFeedback(input);
  }
});

document.addEventListener('paste', event => {
  const input = event.target;
  if (input.id === 'registerName') {
    const pasted = event.clipboardData.getData('text');
    if (/[0-9۰-۹٠-٩]/.test(pasted)) event.preventDefault();
    return;
  }
  if (!input.matches(`${AUTH_TEXT_INPUTS}, ${AUTH_PASSWORD_INPUTS}`)) return;
  const pasted = event.clipboardData.getData('text');
  const allowed = input.matches(AUTH_TEXT_INPUTS) ? /^[A-Za-z0-9_]*$/ : /^[A-Za-z0-9!@#$%^&*()_+=.?-]*$/;
  if (!allowed.test(pasted)) {
    event.preventDefault();
    showAuthInputFeedback(input);
  }
});

document.addEventListener('input', event => {
  const input = event.target;
  if (input.matches(AUTH_TEXT_INPUTS)) {
    const cleaned = input.value.replace(/[^A-Za-z0-9_]/g, '');
    const blockedUsernameCharacter = cleaned !== input.value;
    input.value = cleaned;
    updateUsernameFeedback();
    if (blockedUsernameCharacter) showAuthInputFeedback(input);
  }
  let blockedPasswordCharacter = false;
  if (input.matches(AUTH_PASSWORD_INPUTS)) {
    const cleaned = input.value.replace(/[^A-Za-z0-9!@#$%^&*()_+=.?-]/g, '');
    blockedPasswordCharacter = cleaned !== input.value;
    input.value = cleaned;
  }
  if (input.matches('#resetPassword, #resetConfirm')) updatePasswordFeedback();
  if (input.matches('#password, #registerConfirm')) updateRegistrationPasswordFeedback();
  if (blockedPasswordCharacter) showAuthInputFeedback(input);
});

function restorePhoneChallengeAfterReload() {
  let saved;
  try { saved = JSON.parse(sessionStorage.getItem(PHONE_CHALLENGE_STORAGE_KEY) || 'null'); }
  catch { clearSavedPhoneChallenge(); return; }
  if (!saved?.challengeId || !['code', 'reset'].includes(saved.stage)) return;

  phoneChallenge = saved.challengeId;
  phonePurpose = saved.purpose || 'reset';
  if (saved.stage === 'reset') {
    showPhoneStep('reset');
    document.getElementById('phoneAuthTitle').textContent = 'رمز عبور جدید';
    document.getElementById('phoneAuthSubtitle').textContent = saved.phone || '';
    showPage('phoneAuth');
    return;
  }

  showPhoneStep('code');
  document.getElementById('phoneAuthTitle').textContent = 'تأیید شماره موبایل';
  document.getElementById('phoneAuthSubtitle').textContent = saved.phone || '';
  document.getElementById('phoneAuthSubtitle').dir = 'ltr';
  document.querySelectorAll('[data-otp-digit]').forEach(input => input.value = '');
  // A page refresh restarts the visible two-minute resend countdown.
  resendAt = Date.now() + 120000;
  clearInterval(phoneTimer);
  updateOtpTimer();
  phoneTimer = setInterval(updateOtpTimer, 1000);
  showPage('phoneAuth');
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', restorePhoneChallengeAfterReload, { once: true });
} else {
  restorePhoneChallengeAfterReload();
}
