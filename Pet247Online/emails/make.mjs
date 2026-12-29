// Writes the Pet247 emails (confirm.html, reset.html, changed.html). node emails/make.mjs
// Links open officialpet247.com and need one press there, so mail scanners cannot use them up.
import {writeFile} from 'node:fs/promises';
const SITE = 'https://officialpet247.com', FONT = "font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif";
export const mails = {
  confirm: {subject: 'Welcome to the pack! Please confirm your email', peek: 'One tap and your Pet247 account is ready.', title: 'Welcome to the pack!', say: ['We are so happy you and your dog are here.', 'Confirm your email and we can get started: your dog\'s profile, care reminders, walks, and help if they ever go missing.'],
    button: 'Confirm my email', kind: 'email', small: 'Did not sign up for Pet247? You can ignore this email and nothing will happen.'},
  reset: {subject: 'Let\'s get you back into Pet247', peek: 'Choose a new password for your Pet247 account.', title: 'Forgot your password?', say: ['It happens. Even the cleverest dogs forget where they buried things.', 'Press the button to choose a new password.'],
    button: 'Choose a new password', kind: 'recovery', small: 'Did not ask for this? You can ignore this email. Your password stays the same.'},
  changed: {subject: 'Your Pet247 password was changed', peek: 'If this was you, all is well.', title: 'Your password was changed', say: ['Just keeping watch: the password for your Pet247 account was changed.', 'If this was you, all is well. Give your dog a pat from us.', 'If it was not you, choose a new password straight away.'],
    button: 'Open Pet247', small: 'On the sign-in page, press "Forgot your password?" to choose a new one.'}};
const html = m => { const link = SITE + (m.kind ? `/#mail/${m.kind}/{{ .TokenHash }}` : '/'); return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light"><title>${m.title}</title></head>
<body style="margin:0;padding:0;background:#e6f6ee">
<div style="display:none;max-height:0;overflow:hidden">${m.peek}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#e6f6ee"><tr><td align="center" style="padding:28px 14px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:#ffffff;border-radius:18px;overflow:hidden">
<tr><td align="center" bgcolor="#0b3d2a" style="background:#0b3d2a;padding:28px 24px"><img src="${SITE}/img/logo.png" width="180" height="48" alt="Pet247" style="display:block;border:0;color:#ffffff;font-size:28px;font-weight:700;${FONT}"><img src="${SITE}/img/paws.png" width="150" height="26" alt="" style="display:block;border:0;margin-top:16px"></td></tr>
<tr><td style="padding:32px 30px 8px;${FONT};color:#14231d"><h1 style="margin:0 0 16px;font-size:26px;line-height:1.25;color:#0b6b43">${m.title}</h1>
${m.say.map(t => `<p style="margin:0 0 14px;font-size:16px;line-height:1.55">${t}</p>`).join('\n')}</td></tr>
<tr><td align="center" style="padding:14px 30px 26px"><table role="presentation" cellpadding="0" cellspacing="0"><tr><td align="center" bgcolor="#2fd085" style="background:#2fd085;border-radius:12px"><a href="${link}" style="display:inline-block;padding:15px 30px;${FONT};font-size:17px;font-weight:700;color:#06281a;text-decoration:none">${m.button}</a></td></tr></table></td></tr>
<tr><td style="padding:0 30px 28px;${FONT};font-size:14px;line-height:1.5;color:#4a5d55">${m.kind ? `<p style="margin:0 0 12px">The button opens officialpet247.com and works once. If it does not open, copy this address into your browser:<br><span style="word-break:break-all;color:#0b6b43">${link}</span></p>` : ''}<p style="margin:0">${m.small}</p></td></tr>
<tr><td align="center" style="padding:18px 30px;background:#f3fbf7;${FONT};font-size:13px;line-height:1.5;color:#4a5d55">Pet247, looking out for dogs day and night.<br>We never ask for your password by email.</td></tr>
</table></td></tr></table></body></html>
`; };
for (const [k, m] of Object.entries(mails)) await writeFile(new URL(k + '.html', import.meta.url), html(m));
