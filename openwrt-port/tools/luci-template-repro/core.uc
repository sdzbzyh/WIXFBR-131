export function getuid() { return 0; }
export function getspnam(u) { return { sp_pwdp: '$5$fake' }; }
export function filestat(p) { return null; }
