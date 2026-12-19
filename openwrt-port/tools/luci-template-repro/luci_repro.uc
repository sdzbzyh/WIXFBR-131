import Runtime from 'luci.runtime';

let out = { buf: '' };

function base_env() {
	return {
		http: {
			closed: false,
			getenv: function(n) { return ''; },
			formvalue: function(n) { return null; },
			formvalue_bool: function(n) { return false; },
			prepare_content: function(t) { },
			write: function(...a) { for (let i = 0; i < length(a); i++) out.buf += (a[i] + ''); }
		},
		ubus: { call: function(obj, meth, arg) { return null; } },
		uci: {
			get: function(s,n,o) {
				if (s=='uhttpd' && n=='main' && o=='listen_https') return [ ':443' ];
				return null;
			},
			get_all: function(s,n) { return null; },
			set: function() { return true; }, del: function() { return true; },
			save: function() { return true; }, commit: function() { return true; }
		},
		ctx: { path: [], request_path: [] },
		version: { luciname: 'LuCI', luciversion: 'test' },
		config: { main: {}, apply: {} },
		dispatched: null,
		dispatcher: {
			lang: 'en',
			build_url: function(...a) { return '/cgi-bin/luci'; },
			rollback_pending: function() { return null; },
			load_luabridge: function(optional) { return null; },
			error404: function(t, m) { print('ERROR404: '+t+'\n'); },
			error500: function(t, m) { print('ERROR500: '+t+'\n'); },
			is_authenticated: function() { return false; },
			session_setup: function() { return null; }
		},
		striptags: function(s) { return replace((s + ''), /<[^>]*>/g, ''); },
		entityencode: function(s, noquotes) { return (s + ''); },
		_: function(s) { return s; },
		N_: function(s) { return s; },
		lua_active: false
	};
}

function trial(label, env, scope, modpath) {
	out.buf = '';
	let rt = Runtime(env);
	rt.env.ctx = env.ctx;
	rt.env.dispatched = env.dispatched;
	try {
		rt.render(modpath, scope);
		printf('=== %s: RENDER OK (%d bytes)\n', label, length(out.buf));
	}
	catch (ex) {
		printf('=== %s: THROW: %s\n', label, ex.message);
		if (ex.stacktrace)
			for (let i = 0; i < length(ex.stacktrace) && i < 3; i++) {
				let st = ex.stacktrace[i];
				printf('   frame %d: fn=%s file=%s line=%s\n', i, st.function ?? '?', st.filename ?? '?', st.line ?? '?');
				if (st.context)
					printf('   ctx: %s\n', trim(replace((st.context + ''), /\n/g, ' | ')));
			}
	}
}

trial('T1 theme-sysauth root', base_env(), { duser: 'root', fuser: null }, 'themes/bootstrap/sysauth');
trial('T2 theme-sysauth wrongpw', base_env(), { duser: 'root', fuser: 'bad' }, 'themes/bootstrap/sysauth');
trial('T3 fallback sysauth', base_env(), { duser: 'root', fuser: null }, 'sysauth');
trial('T4 chrome header blank=false', base_env(), { blank_page: false }, 'themes/bootstrap/header');
trial('T5 chrome footer blank=false', base_env(), { blank_page: false }, 'themes/bootstrap/footer');

let e6 = base_env();
e6.version = null;
e6.media_error = 'x';
e6.dispatcher.rollback_pending = function() { return { remaining: 99 }; };
trial('T6 header version=null', e6, { blank_page: false }, 'themes/bootstrap/header');
trial('T7 footer version=null', e6, { blank_page: false }, 'themes/bootstrap/footer');

let e8 = base_env();
e8.version = null;
e8.dispatched = null;
e8.ctx = {};
trial('T8 sysauth all-null', e8, { duser: 'root', fuser: null }, 'themes/bootstrap/sysauth');

// T9-T12: ubus=null（实机真值：connect() 失败=总线死）——历轮桩洞补口
function dead_env() {
	let e = base_env();
	e.ubus = null;
	return e;
}
trial('T9 theme-sysauth ubus=null', dead_env(), { duser: 'root', fuser: null }, 'themes/bootstrap/sysauth');
trial('T10 fallback ubus=null', dead_env(), { duser: 'root', fuser: null }, 'sysauth');
let e11 = dead_env(); e11.version = null;
trial('T11 chrome ubus+ver=null', e11, { blank_page: false }, 'themes/bootstrap/header');
let e12 = dead_env(); e12.version = null; e12.ubus = null;
trial('T12 footer ubus+ver=null', e12, { blank_page: false }, 'themes/bootstrap/footer');
