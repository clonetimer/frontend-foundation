import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { parseStudioFile, serializeStudioDocument } from '../studio/model';
import { projectExportFiles } from '../studio/exporter';
import { addSystemManagementPages } from '../studio/system-management-template';
import { resolveTableWidgetProps, resolveOverlayWidgetProps } from '../studio/data-sources';

const source = readFileSync(new URL('../../../../../../examples/product-r1-pilot/equipment-task.atlas.studio.json', import.meta.url), 'utf8');
describe('Product R1 equipment/task pilot', () => {
  it('imports, preserves shared sources and safe write widgets, then roundtrips', () => {
    const document = parseStudioFile(source);
    expect(document.blueprint.pages.map(p => p.id)).toEqual(['pilot-devices','pilot-tasks']);
    for (const page of document.blueprint.pages) {
      const base = `/api/system/pilot/${page.id.slice(6)}`;
      const table = document.decorations[`${page.id}:table`];
      const create = document.decorations[`${page.id}:create`];
      const toggle = document.decorations[`${page.id}:status`];
      expect(table?.widgetKind).toBe('table');
      expect(create?.widgetKind).toBe('modal');
      expect(toggle?.widgetKind).toBe('management-actions');
      const tableProps = resolveTableWidgetProps(table?.widgetProps ?? {}, document.dataSources);
      expect(tableProps.dataUrl).toBe(base);
      expect(tableProps.deleteUrl).toBe(base+'/{id}');
      expect(tableProps.deleteEtagField).toBe('etag');
      const createProps = resolveOverlayWidgetProps(create?.widgetProps ?? {}, document.dataSources);
      expect(createProps.submitUrl).toBe(base);
      expect(toggle?.widgetProps?.submitUrl).toBe(base+'/{id}');
      expect(toggle?.widgetProps?.actionMode).toBe('status');
    }
    expect(serializeStudioDocument(parseStudioFile(serializeStudioDocument(document)))).toBe(serializeStudioDocument(document));
  });
  it('exports independent business pages and seven system pages with real permission manifest', () => {
    const document = addSystemManagementPages(parseStudioFile(source)).document;
    const files = projectExportFiles(document);
    expect(document.blueprint.pages).toHaveLength(9);
    for (const name of ['pages/pilot-devices.tsx','pages/pilot-tasks.tsx','management/server.py','management/db.py','management/maintenance.py','atlas.studio.json','management/page-permissions.json','system-management-actions.tsx']) {
      expect(files.some(file => file.name === name), name).toBe(true);
    }
    // A plain WidgetPreview has no selected record context in an independent export.
    for (const id of ['pilot-devices','pilot-tasks']) {
      const page = files.find(f => f.name === 'pages/' + id + '.tsx')!.text;
      expect(page).toContain('<StudioRecordWidget kind={"management-actions"}');
      expect(page).not.toContain('<WidgetPreview kind={"management-actions"}');
    }
    // Sidebar mode and the actual aside share a class; never apply fixed width to the shell.
    const css = files.find(f => f.name === 'studio-effects.css')!.text;
    expect(css).toContain('aside.atlas-app-sidebar{width:var(--app-sidebar-width,188px)');
    expect(css).not.toMatch(/(?:^|\n)\.atlas-app-sidebar\{width:/);
    const permissionFile = files.find(f => f.name === 'management/page-permissions.json');
    expect(JSON.parse(permissionFile!.text).pages.map((p: {id:string}) => p.id)).toEqual(['pilot-devices','pilot-tasks']);
    expect(serializeStudioDocument(parseStudioFile(files.find(f => f.name === 'atlas.studio.json')!.text))).toBe(serializeStudioDocument(document));
  });
});
