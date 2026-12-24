import {
  type ExpressionSpecification,
  LngLatBounds,
  type Map,
  Popup,
  type GeoJSONSource,
  type MapMouseEvent,
} from 'maplibre-gl';
import type { Feature, FeatureCollection } from 'geojson';
import { LayerManager, type FeatureFilter } from '@/layers/models';
import { baseUrl } from '@/boot/api';
import { t } from '@/boot/i18n';
import {
  ageGroupOptions,
  buildingTypeOptions,
  countryLabel,
  mechanicalVentilationTypeOptions,
  optionLabel,
  type OptionItem,
  outdoorEnvOptions,
  socioeconomicStatusOptions,
  yesNoOptions,
} from '@/utils/options';
import { COUNTRY_CENTERS } from '@/utils/country-centers';
import { groupBuildings, locateBuildings, type Location, type Mark, type MarkKind } from '@/utils/map-places';
import { Screen } from 'quasar';

const GEOJSON_URL = `${baseUrl}/map/buildings`;
const isSmallScreen = Screen.lt.md;

/** EPFL red ($primary): every country and every place, whatever its studies */
const MARKER_COLOR = '#ff0000';

/** The zoom where the countries give way to their places. */
const PLACE_ZOOM = 4;

/** How long a card stays after the pointer leaves its mark: the time to reach the card and its links. */
const CARD_CLOSE_DELAY = 300;

const SOURCE = 'buildings';
const CIRCLE_LAYERS = ['buildings-places', 'buildings-countries'];
const GAP_LAYER = 'buildings-gaps';
const LAYERS = [...CIRCLE_LAYERS.flatMap((id) => [id, `${id}-label`, `${id}-spacer`]), GAP_LAYER];

/** An invisible image, this wide and high in pixels, that keeps the names off the circles. */
const SPACER_SIZE = 20;

/** The radius of a circle, times a factor, plus an offset: smaller on the world map, where Europe is crowded. */
function radiusAtZoom(factor: number, offset = 0): ExpressionSpecification {
  const radius = (scale: number): ExpressionSpecification => ['+', offset, ['*', scale * factor, ['get', 'radius']]];
  return ['interpolate', ['linear'], ['zoom'], 1, radius(0.65), 4, radius(1)];
}

/** The rows of a building's popup: a property, and the options that name its values (none: the value itself). */
const POPUP_ROWS: [string, OptionItem[] | null][] = [
  ['building_type', buildingTypeOptions],
  ['outdoor_env', outdoorEnvOptions],
  ['age_group', ageGroupOptions],
  ['socioeconomic_status', socioeconomicStatusOptions],
  ['mechanical_ventilation', yesNoOptions],
  ['mechanical_ventilation_types', mechanicalVentilationTypeOptions],
  ['spaces_count', null],
];

/** The buildings as GeoJSON points. The server answers 304 when the browser has them. */
async function fetchBuildings(): Promise<FeatureCollection> {
  const response = await fetch(GEOJSON_URL);
  return (await response.json()) as FeatureCollection;
}

function buildingsCount(count: number): string {
  return t('buildings_with_count', { count: count.toLocaleString('en') }, count);
}

interface StudyCount {
  id: string;
  name: string;
  count: number;
  /** The buildings without coordinates: only their city, or their country, is known. */
  unlocated: number;
}

/** The studies of some buildings, the one with the most buildings first. */
function studiesOf(buildings: Feature[]): StudyCount[] {
  const studies = new globalThis.Map<string, StudyCount>();
  for (const { properties, geometry } of buildings) {
    const id: string = properties?.['study_id'];
    const study = studies.get(id) ?? { id, name: properties?.['study_name'] || id, count: 0, unlocated: 0 };
    study.count += 1;
    if (!geometry) study.unlocated += 1;
    studies.set(id, study);
  }
  return [...studies.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
}

/** The label of a country's buildings without a location: grey, in a dashed box, so that it does not read as a place. */
function drawGapLabel(lines: string[]): ImageData {
  const scale = 2;
  const padding = 7;
  const lineHeight = 15;
  const canvas = document.createElement('canvas');
  const context = canvas.getContext('2d')!;
  const font = (line: number) => `${line ? '' : 'bold '}11px Helvetica, Arial, sans-serif`;
  const widths = lines.map((text, line) => {
    context.font = font(line);
    return context.measureText(text).width;
  });
  const width = Math.ceil(Math.max(...widths)) + 2 * padding;
  const height = lines.length * lineHeight + padding;
  canvas.width = width * scale;
  canvas.height = height * scale;
  context.scale(scale, scale);
  context.fillStyle = 'rgba(255, 255, 255, 0.92)';
  context.strokeStyle = '#757575';
  context.setLineDash([4, 3]);
  context.beginPath();
  context.roundRect(0.5, 0.5, width - 1, height - 1, 4);
  context.fill();
  context.stroke();
  context.fillStyle = '#616161';
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  lines.forEach((text, line) => {
    context.font = font(line);
    context.fillText(text, width / 2, padding / 2 + (line + 0.5) * lineHeight);
  });
  return context.getImageData(0, 0, canvas.width, canvas.height);
}

export class BuildingsLayerManager extends LayerManager {
  buildingsData: FeatureCollection | null = null;
  /** Whether the map shows one mark for each country when it is zoomed out. Set it before `append`. */
  byCountry = true;
  /** The place of each building, found from all of them: a filter moves no place. */
  private locations = new globalThis.Map<Feature, Location>();
  private shown: Feature[] = [];
  private marks = new globalThis.Map<string, Mark>();
  /** The download that `prefetch` starts, for the next `append` to use. */
  private pending: Promise<FeatureCollection> | null = null;

  /**
   * @param studyHref the address of a study's page, from the study identifier
   * @param openStudy go to a study's page, from the study identifier
   */
  constructor(
    private studyHref: (id: string) => string,
    private openStudy: (id: string) => void,
  ) {
    super();
  }

  getId(): string {
    return 'buildings';
  }

  isDefaultVisible(): boolean {
    return true;
  }

  /**
   * Start to download the buildings before the map loads: the map waits for its style and its tiles, and the
   * download runs during that time. The next `append` uses it.
   */
  prefetch(): void {
    this.pending ??= fetchBuildings();
  }

  async append(map: Map): Promise<void> {
    const download = this.pending ?? fetchBuildings();
    this.pending = null;
    this.buildingsData = await download;
    this.locations = locateBuildings(this.buildingsData.features, countryLabel);

    map.addSource(SOURCE, { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    this.show(map, this.buildingsData.features);

    const placeZoom = this.byCountry ? PLACE_ZOOM : 0;
    const ofKind = (kind: MarkKind): ExpressionSpecification => ['==', ['get', 'kind'], kind];
    const levels: { id: string; filter: ExpressionSpecification; zooms: { minzoom?: number; maxzoom?: number } }[] = [
      { id: 'buildings-places', filter: ofKind('place'), zooms: { minzoom: placeZoom } },
    ];
    // no layer at all without the country level: maplibre takes a maxzoom of 0 as none
    if (this.byCountry) {
      levels.push({
        id: 'buildings-countries',
        // a place that no country mark counts shows at every zoom
        filter: ['any', ofKind('country'), ['==', ['get', 'alone'], true]],
        zooms: { maxzoom: placeZoom },
      });
    }
    // the larger circles lie under the smaller ones
    for (const { id, filter, zooms } of levels) {
      map.addLayer({
        id,
        type: 'circle',
        source: SOURCE,
        filter,
        ...zooms,
        layout: { 'circle-sort-key': ['-', ['get', 'count']] },
        paint: {
          'circle-color': MARKER_COLOR,
          'circle-opacity': 0.75,
          'circle-radius': radiusAtZoom(1),
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.5,
        },
      });
    }
    // the names: where they do not all fit, the marks with the most buildings keep theirs
    for (const { id, filter, zooms } of levels) {
      map.addLayer({
        id: `${id}-label`,
        type: 'symbol',
        source: SOURCE,
        filter,
        ...zooms,
        layout: {
          'text-field': ['get', 'label'],
          'text-font': ['Roboto Regular'],
          'text-size': 12,
          'text-variable-anchor': [
            'left',
            'right',
            'top',
            'bottom',
            'top-left',
            'top-right',
            'bottom-left',
            'bottom-right',
          ],
          'text-padding': 1,
          'text-radial-offset': radiusAtZoom(1 / 12, 0.4),
          'text-justify': 'auto',
          'symbol-sort-key': ['-', ['get', 'count']],
        },
        paint: {
          'text-color': '#212121',
          'text-halo-color': '#ffffff',
          'text-halo-width': 1.5,
        },
      });
    }
    // the map places the names of the upper layers first: with the spacers above, a name never covers a circle
    map.addImage('buildings-spacer', {
      width: SPACER_SIZE,
      height: SPACER_SIZE,
      data: new Uint8Array(SPACER_SIZE * SPACER_SIZE * 4),
    });
    for (const { id, filter, zooms } of levels) {
      map.addLayer({
        id: `${id}-spacer`,
        type: 'symbol',
        source: SOURCE,
        filter,
        ...zooms,
        layout: {
          'icon-image': 'buildings-spacer',
          'icon-size': radiusAtZoom(2 / SPACER_SIZE),
          'icon-allow-overlap': true,
          'icon-padding': 0,
        },
      });
    }
    map.addLayer({
      id: GAP_LAYER,
      type: 'symbol',
      source: SOURCE,
      filter: ['==', ['get', 'kind'], 'gap'],
      minzoom: placeZoom,
      layout: {
        'icon-image': ['get', 'icon'],
        'symbol-sort-key': ['-', ['get', 'count']],
      },
    });

    this.addInteractions(map);
  }

  /**
   * On a computer a mark's card shows on hover, and closes when the pointer leaves the mark and the card. A click on a
   * country zooms to its places. A click on another mark opens its study, or shows the card when it has several. On a
   * phone or a tablet a tap shows the card, with a close button.
   */
  private addInteractions(map: Map): void {
    let card: Popup | null = null;
    let cardId: string | null = null;
    let closeTimer: ReturnType<typeof setTimeout> | undefined;
    const closeCard = () => {
      clearTimeout(closeTimer);
      card?.remove();
      card = null;
      cardId = null;
    };
    const closeCardSoon = () => {
      clearTimeout(closeTimer);
      closeTimer = setTimeout(closeCard, CARD_CLOSE_DELAY);
    };
    const showCard = (mark: Mark) => {
      clearTimeout(closeTimer);
      if (cardId === mark.id && card?.isOpen()) return;
      closeCard();
      cardId = mark.id;
      card = new Popup({ className: 'building-card', closeButton: isSmallScreen, maxWidth: '300px', offset: 12 })
        .setLngLat(mark.position)
        .setDOMContent(this.makeMarkElement(mark))
        .addTo(map);
      if (!isSmallScreen) {
        card.getElement().addEventListener('mouseenter', () => clearTimeout(closeTimer));
        card.getElement().addEventListener('mouseleave', closeCardSoon);
      }
    };
    // one handler for all the layers: where marks overlap, only the one on top counts
    const markAt = (event: MapMouseEvent): Mark | undefined => {
      const layers = [...CIRCLE_LAYERS, GAP_LAYER].filter((id) => map.getLayer(id));
      return this.marks.get(map.queryRenderedFeatures(event.point, { layers })[0]?.properties['id']);
    };

    // the two levels do not show together: a card of the level that goes away closes
    map.on('zoomstart', closeCard);

    if (!isSmallScreen) {
      let onMark = false;
      const leaveMark = () => {
        if (!onMark) return;
        onMark = false;
        map.getCanvas().style.cursor = '';
        closeCardSoon();
      };
      map.on('mousemove', (event) => {
        const mark = markAt(event);
        if (!mark) {
          leaveMark();
          return;
        }
        onMark = true;
        map.getCanvas().style.cursor = 'pointer';
        showCard(mark);
      });
      map.on('mouseout', leaveMark);
    }
    map.on('click', (event) => {
      const mark = markAt(event);
      if (!mark) return;
      if (mark.kind === 'country') {
        closeCard();
        this.zoomToCountry(map, mark);
        return;
      }
      const [study, ...others] = studiesOf(mark.buildings);
      if (isSmallScreen || !study || others.length) {
        // after the map's own click, which closes an open card
        setTimeout(() => showCard(mark));
        return;
      }
      // as a link: a click with a modifier key opens the page in a new tab
      const { metaKey, ctrlKey, shiftKey } = event.originalEvent;
      if (metaKey || ctrlKey || shiftKey) window.open(this.studyHref(study.id), '_blank', 'noopener');
      else this.openStudy(study.id);
    });
  }

  /** Move the map to the places of a country, at least as near as they show. */
  private zoomToCountry(map: Map, country: Mark): void {
    const bounds = this.boundsOf((mark) => mark.country === country.country) ?? new LngLatBounds();
    if (bounds.isEmpty()) bounds.extend(country.position);
    const camera = map.cameraForBounds(bounds, { padding: 80, maxZoom: 6 });
    const zoom = Math.max(camera?.zoom ?? 0, PLACE_ZOOM + 0.2);
    // the country does not fit at this zoom, and its middle can be empty: show the place with the most buildings
    const fits = (camera?.zoom ?? 0) >= PLACE_ZOOM;
    map.easeTo({ center: (fits && camera?.center) || this.largestPlace(country.country), zoom });
  }

  /** The position of the place, or the gap, with the most buildings of a country that the map shows. */
  private largestPlace(country: string): Mark['position'] {
    const marks = [...this.marks.values()].filter((mark) => mark.country === country);
    const places = marks.filter((mark) => mark.kind === 'place');
    // without a place the country has only its gap, in the same position as its mark
    return (places.length ? places : marks).reduce((a, b) => (b.buildings.length > a.buildings.length ? b : a))
      .position;
  }

  /** The box of the places and the gaps the map shows now, null when it shows none. */
  private boundsOf(keep: (mark: Mark) => boolean): LngLatBounds | null {
    const bounds = new LngLatBounds();
    for (const mark of this.marks.values()) {
      if (mark.kind !== 'country' && keep(mark)) bounds.extend(mark.position);
    }
    return bounds.isEmpty() ? null : bounds;
  }

  /** The box of everything the map shows now, null when it shows nothing. */
  shownBounds(): LngLatBounds | null {
    return this.boundsOf(() => true);
  }

  setVisible(map: Map, visible: boolean): void {
    const visibility = visible ? 'visible' : 'none';
    LAYERS.forEach((id) => {
      if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', visibility);
    });
  }

  /** The card of a mark: one building with its properties, or the count and the studies of several. */
  private makeMarkElement(mark: Mark): HTMLElement {
    const [first] = mark.buildings;
    if (mark.kind === 'place' && first && mark.buildings.length === 1) return this.makeBuildingElement(first);

    const card = document.createElement('div');
    const title = document.createElement('div');
    title.classList.add('building-card__title');
    title.innerText = mark.name ?? t('map_places.no_city');
    if (mark.kind === 'place' && mark.country) title.innerText += `, ${countryLabel(mark.country)}`;
    card.appendChild(title);

    const studies = studiesOf(mark.buildings);
    const summary = document.createElement('div');
    summary.classList.add('building-card__place');
    summary.innerText = `${buildingsCount(mark.buildings.length)} · ${t('studies_with_count', studies.length)}`;
    card.appendChild(summary);
    if (mark.kind !== 'place') {
      const hint = document.createElement('div');
      hint.classList.add('building-card__place');
      hint.innerText = t(mark.kind === 'gap' ? 'map_places.gap_hint' : 'map_places.country_hint');
      card.appendChild(hint);
    }
    if (mark.kind === 'country') return card;

    const list = document.createElement('ul');
    list.classList.add('building-card__studies');
    for (const study of studies) {
      const item = document.createElement('li');
      const count = document.createElement('div');
      count.classList.add('building-card__place');
      count.innerText = buildingsCount(study.count);
      // the card of a gap says it for all its buildings
      if (mark.kind === 'place' && study.unlocated) {
        count.innerText += ` (${t('map_places.unlocated', { count: study.unlocated.toLocaleString('en') })})`;
      }
      item.append(this.makeStudyLink(study.id, study.name), count);
      list.appendChild(item);
    }
    card.appendChild(list);
    return card;
  }

  /** A link to a study's page: a plain click stays in the app, a click with a modifier key opens a new tab. */
  private makeStudyLink(studyId: string, name: string): HTMLAnchorElement {
    const link = document.createElement('a');
    link.href = this.studyHref(studyId);
    link.classList.add('epfl', 'building-card__study');
    link.onclick = (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      this.openStudy(studyId);
    };
    // two lines at most: the whole name shows on hover
    link.innerText = name;
    link.title = name;
    return link;
  }

  /** A building's card: its study as a link to the study's page, its city, and the properties that have a value. */
  private makeBuildingElement(feature: Feature): HTMLElement {
    const card = document.createElement('div');
    if (!feature.properties) return card;
    const properties = feature.properties;

    const studyId: string = properties['study_id'];
    card.appendChild(this.makeStudyLink(studyId, properties['study_name'] || studyId));

    if (properties['city']) {
      const place = document.createElement('div');
      place.classList.add('building-card__place');
      place.innerText = [properties['city'], properties['country']].filter(Boolean).join(', ');
      card.appendChild(place);
    }

    const fields = document.createElement('dl');
    fields.classList.add('building-card__fields');
    for (const [property, options] of POPUP_ROWS) {
      // mechanical_ventilation_types holds several values, joined by "|". An unknown value, as an empty one, does
      // not show, and a row without a value left does not show.
      const values = String(properties[property] ?? '')
        .split('|')
        .filter((value) => value && value !== 'unknown');
      if (!values.length) continue;
      const label = document.createElement('dt');
      label.innerText = t(`feature.${property}`);
      const value = document.createElement('dd');
      value.innerText = values.map((item) => (options ? optionLabel(options, item) : item)).join(', ');
      fields.append(label, value);
    }
    if (fields.childElementCount) card.appendChild(fields);

    return card;
  }

  /**
   * The building features the map shows now, for the search: each at a point. A building with only a country is in the
   * middle of it, and has no city, so that a search for a city does not lead there.
   */
  shownFeatures(): Feature[] {
    return this.shown.flatMap((feature): Feature[] => {
      const location = this.locations.get(feature);
      if (location?.place) {
        if (feature.geometry) return [feature];
        return [{ ...feature, geometry: { type: 'Point', coordinates: location.place.position } }];
      }
      const center = location && COUNTRY_CENTERS[location.country];
      if (!center) return [];
      return [
        {
          ...feature,
          geometry: { type: 'Point', coordinates: center },
          properties: { ...feature.properties, city: null },
        },
      ];
    });
  }

  filter(map: Map, keep: FeatureFilter): void {
    if (!this.buildingsData) return;
    this.show(
      map,
      this.buildingsData.features.filter((feature) => keep(feature.properties)),
    );
  }

  /** Put the marks of these buildings on the map. */
  private show(map: Map, buildings: Feature[]): void {
    this.shown = buildings;
    const marks = groupBuildings(buildings, this.locations, COUNTRY_CENTERS, countryLabel);
    this.marks = new globalThis.Map(marks.map((mark) => [mark.id, mark]));
    const features = marks.map((mark): Feature => {
      const count = mark.buildings.length;
      return {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: mark.position },
        properties: {
          id: mark.id,
          kind: mark.kind,
          alone: mark.kind === 'place' && !COUNTRY_CENTERS[mark.country],
          count,
          // the area grows with the count, up to a size that leaves the neighbors visible
          radius: Math.min(5 + 0.35 * Math.sqrt(count), 18),
          // a country has the number only: a short label, for more of them to fit in Europe
          label: `${mark.name ?? t('map_places.no_city')}\n${mark.kind === 'country' ? count.toLocaleString('en') : buildingsCount(count)}`,
          ...(mark.kind === 'gap' ? { icon: this.addGapImage(map, mark) } : {}),
        },
      };
    });
    void map.getSource<GeoJSONSource>(SOURCE)?.setData({ type: 'FeatureCollection', features });
  }

  /** Add the label of a gap to the map's images, once for each text. */
  private addGapImage(map: Map, mark: Mark): string {
    const count = mark.buildings.length.toLocaleString('en');
    const lines = [t('map_places.gap', { count, country: mark.name }), t('map_places.gap_reason')];
    const id = `gap:${lines[0]}`;
    if (!map.hasImage(id)) map.addImage(id, drawGapLabel(lines), { pixelRatio: 2 });
    return id;
  }
}
