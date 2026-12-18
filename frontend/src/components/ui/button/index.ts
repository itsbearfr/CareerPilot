// shadcn-vue New York Button, with local Aurora variants.
import type { VariantProps } from 'class-variance-authority'
import { cva } from 'class-variance-authority'
export { default as Button } from './Button.vue'
export const buttonVariants = cva(
  'inline-flex shrink-0 items-center justify-center gap-2 font-medium transition-colors disabled:pointer-events-none disabled:opacity-50',
  {
    variants: {
      variant: { default: 'action-solid', outline: 'action-outline', ghost: 'action-ghost' },
      size: { default: 'px-4 min-h-10', sm: 'px-3 min-h-8', icon: 'size-9' },
    },
    defaultVariants: { variant: 'default', size: 'default' },
  },
)
export type ButtonVariants = VariantProps<typeof buttonVariants>
