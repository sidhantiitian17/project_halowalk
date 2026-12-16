'use strict';
'require view';
'require rpc';
'require uci';

var callServiceList = rpc.declare({ object: 'service', method: 'list', params: [ 'name' ], expect: { '': {} } });

return view.extend({
	load: function() {
		return Promise.all([ L.resolveDefault(callServiceList('halo'), {}), uci.load('halo') ]);
	},
	render: function(data) {
		var svc = data[0] && data[0].halo && data[0].halo.instances && data[0].halo.instances.halo;
		var running = !!(svc && svc.running);
		var enabled = uci.get('halo', 'main', 'enabled') == '1';
		var port = uci.get('halo', 'main', 'api_port') || '8080';
		var url = window.location.protocol + '//' + window.location.hostname + ':' + port + '/';
		var state = !running ? _('The Halo service is not running. Start it in System > Startup.')
			: enabled ? _('Halo is managing traffic on this router.')
			: _('Halo is installed but not turned on yet. Open Halo to run the short setup.');
		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('Halo Gateway')),
			E('div', { 'class': 'cbi-map-descr' }, _('Household Adaptive Link Orchestration: keeps calls and games smooth while others stream or download.')),
			E('div', { 'class': 'cbi-section' }, [
				E('p', {}, state),
				E('p', {}, [ _('Dashboard address for any phone or computer on this network: '), E('code', {}, 'http://halo.lan:' + port) ]),
				E('a', { 'class': 'btn cbi-button cbi-button-action', 'href': url, 'target': '_blank', 'rel': 'noopener' },
					enabled ? _('Open Halo dashboard') : _('Set up Halo'))
			])
		]);
	},
	handleSave: null, handleSaveApply: null, handleReset: null
});
