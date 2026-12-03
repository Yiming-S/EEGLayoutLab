export const FIRST_LAYOUT_EXAMPLE_SLUG = 'bilateral-ear-8';

export function firstLayoutExampleHref(ar: number) {
  return '/layout?' + new URLSearchParams({ example: FIRST_LAYOUT_EXAMPLE_SLUG, ar: String(ar) });
}
