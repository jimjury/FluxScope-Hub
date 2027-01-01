const {Client,Transport}=require('./core/client');
App({
  onLaunch(){this.client=new Client(new Transport(wx));this.demo=false;},
  onHide(){this.client.pause();},
  setDemo(enabled){this.client.disconnect();this.client.clearServer();this.demo=enabled;const api=enabled?require('./core/fixtures').demoWx():wx;this.client=new Client(new Transport(api));if(enabled){Object.assign(this.client,{server:'https://demo.example.com',identity:{project:'演示服务器（合成）',revision:'demo'},resource:'demo-resource',compute:'demo-compute',scope:1});}},
});
