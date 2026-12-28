import type { Page } from '@playwright/test'
import { test, expect } from './fixtures'

// Billing is off on the test server, so its answers are faked here; Stripe is never reached.

const usage = (used: number, limit: number, scope = 'account') => ({ used, limit, scope })

const option = (tier: string, limit: number, cents: number, kind: string) => ({
  tier,
  label: tier,
  fulltext_limit: limit,
  amount_cents: cents,
  kind,
})

const freeStatus = (used: number) => ({
  billing_enabled: true,
  plan: 'free',
  plan_label: 'No review pass yet',
  active: false,
  read_only: false,
  expires_at: null,
  full_text: usage(used, 50),
  title_abstract: usage(0, 500),
  dual_screening_allowed: false,
  currency: 'eur',
  options: [option('pass_250', 250, 4900, 'new'), option('pass_1000', 1000, 12900, 'new')],
  online_payment: true,
})

const mockStatus = (page: Page, projectId: number, status: object) =>
  page.route(`**/api/v1/projects/${projectId}/billing`, (route) => route.fulfill({ json: status }))

test.describe('Buying a review pass', () => {
  test('leads from the account page to checkout', async ({ page, api, pageHelper, testUser }) => {
    const project = await api.createProject(testUser.token)
    await mockStatus(page, project.id, freeStatus(3))
    await page.route('**/api/v1/billing/account', (route) =>
      route.fulfill({
        json: {
          billing_enabled: true,
          currency: 'eur',
          free_full_text: usage(3, 50),
          free_title_abstract: usage(0, 500),
          projects: [
            {
              id: project.id,
              name: project.name,
              plan: 'free',
              plan_label: 'No review pass yet',
              active: false,
              read_only: false,
              expires_at: null,
              full_text_used: 3,
              full_text_limit: null,
              purchase: 'new',
            },
          ],
        },
      })
    )
    let boughtTier: string | null = null
    await page.route(`**/api/v1/projects/${project.id}/billing/checkout`, (route) => {
      boughtTier = route.request().postDataJSON().tier
      return route.fulfill({ json: { url: '/account?fake-checkout' } })
    })
    await pageHelper.loginDirect(testUser.token)
    await page.goto('/account')

    await page.getByTestId('buy-pass').click()
    await expect(page).toHaveURL(`/projects/${project.id}#plan`)
    await expect(page.getByTestId('buy-pass_250')).toBeInViewport()
    await expect(page.getByTestId('pass-prices')).toContainText('€129')

    await page.getByTestId('buy-pass_1000').click()
    await page.waitForURL('/account?fake-checkout')
    expect(boughtTier).toBe('pass_1000')
  })

  test('is offered in the sidebar and when the allowance is used up', async ({ page, api, pageHelper, testUser }) => {
    const project = await api.createProject(testUser.token)
    await mockStatus(page, project.id, freeStatus(50))
    await pageHelper.loginDirect(testUser.token)
    await page.goto(`/projects/${project.id}/articles`)

    const banner = page.getByTestId('allowance-banner')
    await expect(banner).toContainText('The free AI allowance of 50 full texts is used up.')
    await banner.getByRole('link', { name: 'Get a review pass' }).click()
    await expect(page.getByTestId('buy-pass_250')).toBeInViewport()

    await page.getByTestId('project-sidebar').getByRole('link', { name: 'Criteria' }).click()
    await page.getByTestId('project-sidebar').getByRole('link', { name: 'Review pass' }).click()
    await expect(page.getByTestId('buy-pass_250')).toBeInViewport()
  })

  test('is not offered to reviewers', async ({ page, api, pageHelper, testUser }) => {
    const project = await api.createProject(testUser.token)
    const reviewer = await api.addMember(testUser.token, project.id, 'reviewer')
    await mockStatus(page, project.id, freeStatus(50))
    await pageHelper.loginDirect(reviewer.token)
    await page.goto(`/projects/${project.id}`)

    await expect(page.getByTestId('allowance-banner')).toContainText('Ask the project owner')
    await expect(page.getByTestId('plan-card')).toContainText('Only the project owner can buy a pass.')
    await expect(page.getByTestId('buy-pass_250')).toHaveCount(0)
    await expect(page.getByTestId('project-sidebar').getByRole('link', { name: 'Review pass' })).toHaveCount(0)
  })
})
