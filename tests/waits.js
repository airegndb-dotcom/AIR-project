// How long the tests wait. A slow, cold computer needs long to open the sheet the first time, so only
// that (and loading it again) has a long limit. A button or field that does not come is a fault soon.
module.exports = page => { page.setDefaultTimeout(6000); page.setDefaultNavigationTimeout(60000); };
