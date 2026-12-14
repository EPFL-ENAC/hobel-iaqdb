import { type Map, Popup, type GeoJSONSource, type GeoJSONFeature } from 'maplibre-gl';
import type { Feature, FeatureCollection } from 'geojson';
import Spiderfy, { type SpiderfyOptions } from '@nazka/map-gl-js-spiderfy';
import { LayerManager, type FeatureFilter } from '@/layers/models';
import { baseUrl } from '@/boot/api';
import { t } from '@/boot/i18n';
import {
  ageGroupOptions,
  buildingTypeOptions,
  mechanicalVentilationTypeOptions,
  optionLabel,
  type OptionItem,
  outdoorEnvOptions,
  socioeconomicStatusOptions,
  yesNoOptions,
} from '@/utils/options';
import { Screen } from 'quasar';

const GEOJSON_URL = `${baseUrl}/map/buildings`;
const isSmallScreen = Screen.lt.md;

/** EPFL red ($primary): every building and every cluster count, whatever its study */
const MARKER_COLOR = '#ff0000';

/** How long a building's card stays after the pointer leaves its dot: the time to reach the card and its link. */
const CARD_CLOSE_DELAY = 300;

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

export class BuildingsLayerManager extends LayerManager {
  buildingsData: FeatureCollection | null = null;
  filteredData: FeatureCollection | null = null;
  spiderfy: Spiderfy | null = null;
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
    const [geoJson, { data: image }] = await Promise.all([download, map.loadImage('/circle.png')]);
    this.buildingsData = geoJson;

    map.addImage('marker-icon', image,  { sdf: true });

    map.addSource('buildings', {
      type: 'geojson',
      data: this.buildingsData,
      cluster: true,
    });

    // a cluster: a white disc with its count in EPFL red ($primary), lifted from the light map by a soft
    // shadow: a larger, blurred, faint black circle under it, a little lower, as the EPFL menus' shadow
    map.addLayer({
      id: 'buildings-clusters-shadow',
      type: 'circle',
      source: 'buildings',
      filter: ['has', 'point_count'],
      paint: {
        'circle-radius': 25,
        'circle-blur': 0.4,
        'circle-color': '#000000',
        'circle-opacity': 0.1,
        'circle-translate': [0, 1],
      },
    });

    map.addLayer({
      id: 'buildings-clusters',
      type: 'symbol',
      source: 'buildings',
      filter: ['has', 'point_count'],
      layout: {
        'icon-image': 'marker-icon',
        'icon-allow-overlap': true,
        // 25px circle.png at 1.6: about 40px, room for a 3-digit count
        'icon-size': 1.6,
      },
      paint: {
        'icon-color': '#ffffff',
      },
    });

    map.addLayer({
      id: 'buildings-cluster-count',
      type: 'symbol',
      source: 'buildings',
      layout: {
        'text-field': '{point_count_abbreviated}',
        'text-font': ['Roboto Regular'],
        'text-size': 14,
      },
      paint: {
        'text-color': MARKER_COLOR,
      },
    });

    map.addLayer({
      id: 'buildings-unclustered-point',
      type: 'circle',
      source: 'buildings',
      filter: ['!', ['has', 'point_count']],
      paint: {
        'circle-color': MARKER_COLOR,
        'circle-radius': 10,
      },
    });

    // A building's card. On a computer it shows on hover, and closes when the pointer leaves the dot and the card. A
    // click on the dot opens the study's page, as the link in the card. On a phone or a tablet a tap shows the card,
    // with a close button.
    let card: Popup | null = null;
    let closeTimer: ReturnType<typeof setTimeout> | undefined;
    const closeCard = () => {
      clearTimeout(closeTimer);
      card?.remove();
      card = null;
    };
    const closeCardSoon = () => {
      clearTimeout(closeTimer);
      closeTimer = setTimeout(closeCard, CARD_CLOSE_DELAY);
    };
    const showCard = (feature: Feature, coordinates: [number, number]) => {
      closeCard();
      card = new Popup({ className: 'building-card', closeButton: isSmallScreen, maxWidth: '280px', offset: 12 })
        .setLngLat(coordinates)
        .setDOMContent(this.makeBuildingElement(feature))
        .addTo(map);
      if (!isSmallScreen) {
        card.getElement().addEventListener('mouseenter', () => clearTimeout(closeTimer));
        card.getElement().addEventListener('mouseleave', closeCardSoon);
      }
    };
    const setPointer = (on: boolean) => {
      map.getCanvas().style.cursor = on ? 'pointer' : '';
    };
    // as a link: a click with a modifier key opens the page in a new tab
    const openStudyOf = (feature: Feature, event: MouseEvent) => {
      const studyId: string = feature.properties?.['study_id'];
      if (event.metaKey || event.ctrlKey || event.shiftKey) window.open(this.studyHref(studyId), '_blank', 'noopener');
      else this.openStudy(studyId);
    };

    // the leaves of a cluster spread out around it: the card shows at the pointer, as a leaf is not at its building
    const options: SpiderfyOptions = {
      ...(isSmallScreen
        ? {
            onLeafClick: (leaf: GeoJSONFeature, event) => showCard(leaf, [event.lngLat.lng, event.lngLat.lat]),
          }
        : {
            // the plugin gives null when the pointer leaves a leaf
            onLeafHover: (leaf: GeoJSONFeature | null, event) => {
              setPointer(!!leaf);
              if (leaf) showCard(leaf, [event.lngLat.lng, event.lngLat.lat]);
              else closeCardSoon();
            },
            onLeafClick: (leaf: GeoJSONFeature, event) => openStudyOf(leaf, event.originalEvent),
          }),
      closeOnLeafClick: !isSmallScreen,
      forceSpiderifyMinZoom: 8,
      circleSpiralSwitchover: 10,
      spiderLeavesLayout: {
        'icon-image': 'marker-icon',
        'icon-allow-overlap': true,
        'icon-size': 1,
      },
      spiderLeavesPaint: {
        'icon-color': MARKER_COLOR,
      },
    };
    this.spiderfy = new Spiderfy(map, options);
    this.spiderfy?.applyTo('buildings-clusters');

    const pointCoordinates = (feature: Feature) =>
      feature.geometry.type === 'Point' ? (feature.geometry.coordinates.slice() as [number, number]) : null;
    if (isSmallScreen) {
      map.on('click', 'buildings-unclustered-point', (e) => {
        const feature = e.features?.[0];
        const coordinates = feature && pointCoordinates(feature);
        if (feature && coordinates) showCard(feature, coordinates);
      });
    } else {
      map.on('mouseenter', 'buildings-unclustered-point', (e) => {
        setPointer(true);
        const feature = e.features?.[0];
        const coordinates = feature && pointCoordinates(feature);
        if (feature && coordinates) showCard(feature, coordinates);
      });
      map.on('mouseleave', 'buildings-unclustered-point', () => {
        setPointer(false);
        closeCardSoon();
      });
      map.on('click', 'buildings-unclustered-point', (e) => {
        const feature = e.features?.[0];
        if (feature) openStudyOf(feature, e.originalEvent);
      });
    }

    map.on('mouseenter', 'buildings-clusters', () => {
      map.getCanvas().style.cursor = 'pointer';
    });
    map.on('mouseleave', 'buildings-clusters', () => {
      map.getCanvas().style.cursor = '';
    });
  }

  setVisible(map: Map, visible: boolean): void {
    const visibility = visible ? 'visible' : 'none';
    [
      'buildings-clusters-shadow',
      'buildings-clusters',
      'buildings-cluster-count',
      'buildings-unclustered-point',
    ].forEach((id) => {
      map.setLayoutProperty(id, 'visibility', visibility);
    });
  }

  /** A building's card: its study as a link to the study's page, its city, and the properties that have a value. */
  makeBuildingElement = (feature: Feature): HTMLElement => {
    const card = document.createElement('div');
    if (!feature.properties) return card;
    const properties = feature.properties;

    // the study's page, as a link: a plain click stays in the app, a click with a modifier key opens a new tab
    const studyId: string = properties['study_id'];
    const link = document.createElement('a');
    link.href = this.studyHref(studyId);
    link.classList.add('epfl', 'building-card__study');
    link.onclick = (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      this.openStudy(studyId);
    };
    // two lines at most: the whole name shows on hover
    link.innerText = properties['study_name'] || studyId;
    link.title = link.innerText;
    card.appendChild(link);

    if (properties['city']) {
      const place = document.createElement('div');
      place.classList.add('building-card__place');
      place.innerText = `${properties['city']}, ${properties['country']}`;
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
  };

  /** The building features the map shows now: all of them, less the ones the filters remove. */
  shownFeatures(): Feature[] {
    return (this.filteredData ?? this.buildingsData)?.features ?? [];
  }

  filter(map: Map, keep: FeatureFilter): void {
    if (!this.buildingsData) return;

    const filteredFeatures = this.buildingsData.features.filter((feature) => keep(feature.properties));
    this.filteredData = {
      ...this.buildingsData,
      features: filteredFeatures,
    };
    void map.getSource<GeoJSONSource>('buildings')?.setData(this.filteredData);
  }
}
