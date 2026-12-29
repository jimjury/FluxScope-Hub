"""Follow visible disclosures before using preserved controls in reorganized layouts."""
def reveal_control(page,selector):
    page.wait_for_function('!window.FluxWorkbenchLayout || !!document.body.dataset.workbenchLayout')
    page.evaluate('async()=>{await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}')
    target=page.locator(selector).first
    if target.count():
        panel=target.evaluate("e=>e.closest('[role=tabpanel].maintenance-panel')?.id||''")
        if panel and not page.locator('#'+panel).is_visible():
            page.locator('[role=tab][aria-controls="'+panel+'"]').click()
    if page.locator('body').evaluate("e=>e.classList.contains('mobile-layout')"):
        owner=target.evaluate("e=>e.closest('dialog')?.getAttribute('aria-label')||''") if target.count() else ''
        for title in ('参数与连接','更多操作','图表工具'):
            dialog=page.get_by_role('dialog',name=title,exact=True)
            if dialog.is_visible() and owner!=title:
                dialog.get_by_role('button',name='关闭',exact=True).click()
                page.wait_for_function("!document.querySelector('dialog[open]') && !history.state?.fluxscopeNavigation?.dialogs?.length")
        if target.count() and target.evaluate("e=>!!e.closest('.inputs-card')"):
            page.get_by_role('button',name='输入',exact=True).click()
        if owner in ('参数与连接','更多操作','图表工具'):
            dialog=page.get_by_role('dialog',name=owner,exact=True)
            if not dialog.is_visible():
                page.get_by_role('button',name={'参数与连接':'参数','更多操作':'更多','图表工具':'图表工具'}[owner],exact=True).click()
            group=target.evaluate("e=>e.closest('.parameter-section')?.dataset.parameter||''")
            if group:
                dialog.get_by_role('group',name='参数分组').get_by_role('button',name={'model':'模型','data':'数据','settings':'设置'}[group],exact=True).click()
    elif target.count() and target.evaluate("node=>!!node.closest('#plotExtras')") and page.locator('#plotMore').get_attribute('aria-expanded')!='true':
        page.locator('#plotMore').click()
    # XPath ancestors are returned in document order, so outer menus open first.
    for parent in target.locator('xpath=ancestor::details').all():
        if not parent.evaluate('node=>node.open'):
            parent.locator(':scope>summary').click()
    page.evaluate('async()=>{await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}')
    return target

def click_control(page,selector):
    if selector=='#sdOpen':
        page.wait_for_function('!window.FluxWorkbenchLayout || !!document.body.dataset.workbenchLayout')
        if page.locator('body').evaluate("e=>e.classList.contains('mobile-layout')") and page.locator('#menuSDOpen').count():
            # Follow the actual mobile More entry. Its delegate opens the original
            # SD dialog and closes More; the desktop rail control remains unchanged.
            reveal_control(page,'#menuSDOpen').click()
            return
    reveal_control(page,selector).click()

def set_playback_speed(page,value):
    # Existing scenarios use the former slider indices; keep their intended rate.
    value={'0':'0','1':'0','2':'1','3':'2','4':'3','5':'3','6':'3'}.get(str(value),str(value))
    page.wait_for_function('!window.FluxWorkbenchLayout || !!document.body.dataset.workbenchLayout')
    selector='#mobileSpeed' if page.locator('#mobileSpeed').is_visible() else '#speedRange'
    target=reveal_control(page,selector)
    if selector=='#mobileSpeed':target.select_option(value)
    else:target.fill(value)
