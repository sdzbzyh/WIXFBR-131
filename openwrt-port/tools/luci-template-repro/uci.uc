export function cursor() {
	return {
		get: function(s, n, o) {
			if (s == 'luci' && n == 'main' && o == 'mediaurlbase')
				return '/luci-static/bootstrap';
			if (s == 'luci' && n == 'main' && o == 'resourcebase')
				return '/luci-static/resources';
			return null;
		},
		get_all: function(s, n) { return null; }
	};
}
