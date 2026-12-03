## How readings are combined

The studies in the database measure at different time steps, from one minute to several days. To compare these readings, Explore calculates means over common time intervals.

#### Hourly, daily and space means

For each dataset, space, instrument and pollutant, Explore calculates:

- Hourly mean: the mean of the readings in each clock hour, in the local time that the study recorded. For example, up to 60 readings for an instrument that reads every minute, or 6 for an instrument that reads every 10 minutes.
- Daily mean: the mean of the readings on each day. Readings that cover only part of a day still give a daily mean.
- Space mean: the mean of all the readings in a space in the selected period.

An hour or a day without readings has no mean.

#### Which mean a chart uses

Most charts use the averaging time of the reference. A one-hour reference compares with hourly means, and a daily reference with daily means. A yearly reference compares with space means. Readings that cover less than one year still give a space mean.

Charts without a reference use daily means. The monthly pattern always shows daily means, but its share above the reference uses the averaging time of the reference.

The relationship charts pair the hourly means of two pollutants from the same dataset, space and hour. They put the pairs of all the selected datasets together.

The reading note under the title of each chart says which mean it uses.

#### How much each record counts

The medians, the percentiles and the shares above a reference count each hourly or daily mean once. A long record thus counts more than a short one. Datasets and spaces do not have equal weight.

The record counts, for example in "Records by pollutant", count each reading before Explore calculates the means.

#### What is left out, and what is not

Explore leaves out summary statistics that a study reports, for example a monthly mean or a 95th percentile. The database keeps them, but the charts do not show them yet.

Explore includes samples taken over several days, for example from passive samplers. Each sample counts as one reading in the first hour and on the first day of its period. The charts can thus compare a mean over several days with an hourly or daily reference. Such a comparison cannot tell whether the concentration went above a short-term reference. This applies most to formaldehyde, nitrogen dioxide and benzene.
