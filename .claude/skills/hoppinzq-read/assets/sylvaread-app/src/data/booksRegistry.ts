import { ProjectBook } from '../types/bookSchema';
import { validateProjectBookJson } from './skillSchemaSpec';

// Standalone snapshot registry: books come exclusively from ./imported-books/*.json
// — the output folder of the hoppinzq-read skill. Invalid files are skipped with a
// console warning instead of breaking startup. The factory ships one welcome book,
// so there is always something to render on first launch.
const importedModules = import.meta.glob('./imported-books/*.json', {
  eager: true,
}) as Record<string, { default?: unknown }>;

const importedBooks: ProjectBook[] = [];
const seenIds = new Set<string>();
for (const [file, mod] of Object.entries(importedModules)) {
  const result = validateProjectBookJson(JSON.stringify(mod?.default ?? mod));
  if (result.valid && result.book && !seenIds.has(result.book.id)) {
    seenIds.add(result.book.id);
    importedBooks.push(result.book);
  } else if (!result.valid) {
    console.warn('[hoppinzq-read] imported-books entry skipped:', file, result.errors);
  }
}

export const BUILT_IN_BOOKS: ProjectBook[] = importedBooks;
