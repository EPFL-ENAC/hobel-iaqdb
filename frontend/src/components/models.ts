import type { Variable } from '@/models';

export interface DataFile {
  file: File;
  variables: Variable[];
}

/** A value of a study record as the study page shows it: empty when null, undefined or blank */
export type DetailValue = string | number | null | undefined;

export interface DetailField {
  label: string;
  value: DetailValue;
}

export interface DetailColumn<T> {
  name: string;
  label: string;
  value: (row: T) => DetailValue;
  align?: 'left' | 'right';
}

export interface TableRequestProps {
  pagination: {
    page: number;
    rowsPerPage: number;
    sortBy: string;
    descending: boolean;
  };
}