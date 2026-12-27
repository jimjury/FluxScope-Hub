"""Follow visible disclosures before using preserved controls in reorganized layouts."""
def reveal_control(page,selector):
    page.wait_for_function('!window.FluxWorkbenchLayout || !!document.body.dataset.workbenchLayout')
    target=page.locator(selector)
    # XPath ancestors are returned in document order, so outer menus open first.
    for parent in target.locator('xpath=ancestor::details').all():
        if not parent.evaluate('node=>node.open'):
            parent.locator(':scope>summary').click()
    return target

def click_control(page,selector):
    reveal_control(page,selector).click()
