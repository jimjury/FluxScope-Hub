"""Real original observatory, touch work areas and multiple visual states; synthetic results."""
from pathlib import Path
from playwright.sync_api import expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/android-mobile';OUT.mkdir(parents=True,exist_ok=True)
def check_mobile(page,direct):
 before=page.evaluate('({run:S.run,count:S.points.length,rmse:S.summary.RMSE})')
 for width,height in [(320,740),(375,812),(412,915),(680,900),(768,1024),(812,375)]:
  page.set_viewport_size({'width':width,'height':height});page.evaluate('scrollTo(0,0)');page.wait_for_timeout(150)
  for view,label,selector in [('chart','轨迹','.chart-card'),('metrics','指标','.metric-grid'),('inputs','输入','.inputs-card')]:
   page.get_by_role('button',name=label,exact=True).click();expect(page.locator(selector)).to_be_visible();page.wait_for_timeout(100)
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,height,view)
   assert page.locator('.card:visible').evaluate_all('items=>items.every(e=>e.scrollWidth<=e.clientWidth+1)'),(width,height,view,'card overflow')
   if view=='metrics':expect(page.locator('.residual-chart')).to_be_visible()
   else:expect(page.locator('.residual-chart')).to_be_hidden()
   assert page.locator('.mobile-work-views button').evaluate_all('items=>items.every(e=>e.getBoundingClientRect().height>=44)'),(width,view,'touch')
   # The approved execute/pause slot exposes one of the two original handlers.
   for button in page.locator('.transport-buttons button:visible').all():
    assert button.bounding_box()['height']>=44
   if width in (375,812):page.screenshot(path=str(OUT/(('direct' if direct else 'device')+f'-{width}-{view}.png')),full_page=True)
   if view=='inputs' and width<600:
    expect(page.locator('#featureCharts canvas')).to_have_count(1)
    page.locator('#signalNext').click();page.wait_for_function('S.signalView.page===1');page.locator('#signalPrev').click();page.wait_for_function('S.signalView.page===0')
  page.get_by_role('button',name='轨迹',exact=True).click()
  page.get_by_role('button',name='参数',exact=True).click();dialog=page.get_by_role('dialog',name='参数与连接',exact=True);expect(dialog).to_be_visible();dialog.get_by_role('group',name='参数分组').get_by_role('button',name='设置',exact=True).click();expect(page.locator('#inputKind')).to_be_visible()
  assert dialog.evaluate('e=>e.scrollWidth<=e.clientWidth'),(width,'params')
  if width in (375,812):page.screenshot(path=str(OUT/f'parameters-{width}.png'),full_page=True)
  dialog.get_by_role('button',name='关闭',exact=True).click()
  page.get_by_role('button',name='图表工具',exact=True).click();tools=page.get_by_role('dialog',name='图表工具',exact=True);expect(tools).to_be_visible();page.locator('#chartZoomIn').click()
  page.wait_for_function('document.getElementById("mainChart")._chart.points.length<13788')
  page.locator('#chartZoomReset').click();page.wait_for_function('document.getElementById("mainChart")._chart.points.length===13788');tools.get_by_role('button',name='关闭',exact=True).click()
  assert page.evaluate('S.points.length')==before['count']
 page.set_viewport_size({'width':375,'height':812});page.get_by_role('button',name='更多',exact=True).click();more=page.get_by_role('dialog',name='更多操作',exact=True);expect(more).to_be_visible()
 page.locator('#themeToggle').click();page.screenshot(path=str(OUT/'more-theme.png'),full_page=True);page.locator('#themeToggle').click();more.get_by_role('button',name='关闭',exact=True).click()
 page.set_viewport_size({'width':1440,'height':1000});page.wait_for_timeout(100)
 assert page.evaluate('({run:S.run,count:S.points.length,rmse:S.summary.RMSE})')==before
source=(ROOT/'tests/full_cloud_studio_browser.py').read_text(encoding='utf-8')
anchor="  expect(page.locator('#remoteRunSource')).to_contain_text('Cloud weight')"
assert source.count(anchor)==1
source=source.replace(anchor,anchor+'\n  check_mobile(page,direct)')
exec(compile(source,str(ROOT/'tests/full_cloud_studio_browser.py'),'exec'),{'__file__':str(ROOT/'tests/full_cloud_studio_browser.py'),'__name__':'__main__','check_mobile':check_mobile})
print('PASS mobile work areas: portrait, medium, landscape; parameters/tools dialogs; chart zoom; touch geometry; original points/metrics preserved')
