import { ref } from 'vue';
import type { FilterSection } from '@/composables/useFilterDraft';

/**
 * A request to open the filter dialog on a section, from outside the filter
 * bar that holds the dialog: "Choose comparable buildings" of "Compare my
 * data" (#234). The filter bar opens the dialog and clears the request.
 */
export const filterDialogRequest = ref<FilterSection | null>(null);

export function openFilterDialog(section: FilterSection): void {
  filterDialogRequest.value = section;
}
