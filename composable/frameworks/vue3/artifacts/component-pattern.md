# Typed selection component

The parent supplies the translated label and owns persistence. The button works from the keyboard and exposes its state to assistive technology.

```vue
<script setup lang="ts">
const props = defineProps<{ label: string; selected: boolean; busy: boolean }>()
const emit = defineEmits<{ change: [selected: boolean] }>()
</script>

<template>
  <button type="button" :disabled="props.busy" :aria-pressed="props.selected"
          @click="emit('change', !props.selected)">
    {{ props.label }}
  </button>
</template>
```

Test both initial states and confirm that one click emits the inverse value exactly once. A busy control emits nothing. For a failed save, render the previous value and show a retry action in the parent.
