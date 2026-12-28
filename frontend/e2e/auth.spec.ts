import { test, expect } from './fixtures'
import { requestCode } from './mail'

test.describe('Authentication Flow', () => {
  test('should redirect to login when not authenticated', async ({ page }) => {
    await page.goto('/dashboard')
    // The router keeps the target in ?redirect=
    await page.waitForURL(/\/login(\?|$)/)
    expect(new URL(page.url()).searchParams.get('redirect')).toBe('/dashboard')
  })

  test('signs up with an emailed code', async ({ page, pageHelper }) => {
    const uid = Math.random().toString(36).slice(2, 10)
    const email = `new_user_${uid}@test.com`

    await page.goto('/register')
    await page.locator('#name').fill(`New User ${uid}`)
    await page.locator('#email').fill(email)
    await pageHelper.enterCode(email, () => page.getByRole('button', { name: 'Email me a code' }).click())

    await page.waitForURL('/dashboard', { timeout: 10000 })
    await expect(page.getByRole('heading', { name: 'Projects' })).toBeVisible()
  })

  test('signs in with a code and returns to the requested page', async ({ page, api, pageHelper }) => {
    const user = await api.register()
    await page.goto('/account')
    await page.waitForURL(/\/login\?redirect=/)
    await page.locator('#email').fill(user.email)
    await pageHelper.enterCode(user.email, () => page.getByRole('button', { name: 'Email me a code' }).click())
    await page.waitForURL('/account', { timeout: 10000 })
    await expect(page.getByTestId('account-email')).toHaveText(user.email)
  })

  test('shows an error for a wrong code and accepts the right one after', async ({ page, api }) => {
    const user = await api.register()
    await page.goto('/login')
    await page.locator('#email').fill(user.email)
    const code = await requestCode(user.email, () => page.locator('button[type="submit"]').click())

    await expect(page.locator('#code')).toBeFocused()
    await page.locator('#code').fill('12')
    await page.locator('#code').press('Enter')
    await expect(page.getByRole('alert')).toHaveText('Enter the 6 digits from the email')
    await page.locator('#code').fill(code === '000000' ? '111111' : '000000')
    await page.locator('#code').press('Enter')
    await expect(page.getByRole('alert')).toHaveText('This code is incorrect or has expired')

    // Pasted with a space in the middle
    await page.locator('#code').fill(`${code.slice(0, 3)} ${code.slice(3)}`)
    await page.locator('#code').press('Enter')
    await page.waitForURL('/dashboard', { timeout: 10000 })
  })

  test('sends a new code after a pause', async ({ page, api }) => {
    await page.clock.install()
    const user = await api.register()
    await page.goto('/login')
    await page.locator('#email').fill(user.email)
    await requestCode(user.email, () => page.locator('button[type="submit"]').click())

    const resend = page.getByTestId('resend-code')
    await expect(resend).toBeDisabled()
    await page.clock.runFor(31_000)
    const code = await requestCode(user.email, () => resend.click())
    await expect(page.getByRole('status')).toContainText('We sent a new code')
    await page.locator('#code').fill(code)
    await page.locator('#code').press('Enter')
    await page.waitForURL('/dashboard', { timeout: 10000 })
  })

  test('does not say whether an address has an account', async ({ page }) => {
    await page.goto('/login')
    await page.locator('#email').fill('nonexistent@test.com')
    await page.locator('button[type="submit"]').click()
    await expect(page.getByTestId('code-form')).toContainText('nonexistent@test.com')
    await expect(page.getByRole('alert')).toHaveCount(0)
    await page.getByRole('button', { name: 'Use another address' }).click()
    await expect(page.locator('#email')).toBeVisible()
  })

  test('should navigate between login and register pages', async ({ page }) => {
    // Start at login
    await page.goto('/login')
    expect(page.url()).toContain('/login')

    // Click link to register
    await page.getByRole('link', { name: /register|sign up|create account/i }).click()
    await page.waitForURL('/register')
    expect(page.url()).toContain('/register')

    // Click link back to login
    await page.getByRole('link', { name: /login|sign in/i }).click()
    await page.waitForURL('/login')
    expect(page.url()).toContain('/login')
  })

  test('should show the site header on the sign-in page', async ({ page }) => {
    await page.goto('/login')
    await expect(page.getByRole('banner').getByRole('link', { name: 'Excludr' })).toHaveAttribute('href', '/')
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  })

  test('should log out without a connection error', async ({ page, pageHelper, testUser }) => {
    const socket = page.waitForEvent('websocket')
    await pageHelper.loginViaUI(testUser.email)
    // Let the live-updates socket open so logout closes an open connection
    await socket
    await page.waitForTimeout(500)
    await page.getByTestId('logout').click()
    await page.waitForURL('/login')

    // A deliberate close must not be reported as a lost connection
    await page.waitForTimeout(1000)
    // Counted once: a retrying assertion would just wait for the toast to fade
    expect(await page.getByText(/WebSocket connection lost|not connected/i).count()).toBe(0)
  })

  test('should persist auth across page reload', async ({ page, pageHelper, testUser }) => {
    // Login using helper
    await pageHelper.loginViaUI(testUser.email)

    // Verify we're at dashboard
    await expect(page.getByRole('heading', { name: 'Projects' })).toBeVisible()

    // Reload the page
    await page.reload()

    // Should still be authenticated and at dashboard
    await expect(page).toHaveURL('/dashboard')
    await expect(page.getByRole('heading', { name: 'Projects' })).toBeVisible()

    // Verify token exists in localStorage
    const token = await page.evaluate(() => localStorage.getItem('excludr_token'))
    expect(token).toBeTruthy()
  })

  test('should redirect to login after token is cleared', async ({ page, pageHelper, testUser }) => {
    // Login using helper
    await pageHelper.loginViaUI(testUser.email)

    // Verify we're authenticated
    await expect(page.getByRole('heading', { name: 'Projects' })).toBeVisible()

    // Clear localStorage (remove token)
    await page.evaluate(() => localStorage.clear())

    // Navigate to dashboard
    await page.goto('/dashboard')

    // Should redirect to login
    await page.waitForURL(/\/login(\?|$)/, { timeout: 10000 })
  })
})
