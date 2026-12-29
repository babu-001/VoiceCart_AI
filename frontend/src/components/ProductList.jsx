import React from 'react';

export function ProductList({
  products,
  totalCount,
  hasMore,
  featured,
  bestsellers,
  brands,
  searchQuery,
  brandFilter,
  maxPriceFilter,
  sortBy,
  onSearchQueryChange,
  onBrandFilterChange,
  onMaxPriceChange,
  onSortChange,
  onApplyFilters,
  onLoadMore,
  selectedProductId,
  onSelectProduct,
  onAskDetails,
  onAddToCart,
}) {
  return (
    <section aria-labelledby="products-heading" className="card">
      <div className="catalog-header">
        <h2 id="products-heading">
          Electronics Catalog (Showing {products.length} of {totalCount})
        </h2>
      </div>

      <form
        className="filter-bar"
        onSubmit={(e) => {
          e.preventDefault();
          onApplyFilters();
        }}
      >
        <div className="control-group">
          <label htmlFor="catalog-search">Search Products</label>
          <input
            id="catalog-search"
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchQueryChange(e.target.value)}
            placeholder="Name, brand, or spec..."
          />
        </div>

        <div className="control-group">
          <label htmlFor="brand-filter">Brand</label>
          <select
            id="brand-filter"
            value={brandFilter}
            onChange={(e) => onBrandFilterChange(e.target.value)}
          >
            <option value="All">All Brands</option>
            {brands.map((b) => (
              <option key={b} value={b}>
                {b}
              </option>
            ))}
          </select>
        </div>

        <div className="control-group">
          <label htmlFor="max-price-filter">Max Price (₹)</label>
          <input
            id="max-price-filter"
            type="text"
            value={maxPriceFilter}
            onChange={(e) => onMaxPriceChange(e.target.value)}
            placeholder="e.g. 20000"
          />
        </div>

        <div className="control-group">
          <label htmlFor="sort-select">Sort By</label>
          <select id="sort-select" value={sortBy} onChange={(e) => onSortChange(e.target.value)}>
            <option value="popularity">Popularity</option>
            <option value="price_asc">Price: Low to High</option>
            <option value="price_desc">Price: High to Low</option>
            <option value="rating">Customer Rating</option>
          </select>
        </div>

        <div className="control-group filter-submit">
          <button type="submit" className="btn-primary">
            Apply Filters
          </button>
        </div>
      </form>

      {featured && featured.length > 0 && (
        <div className="highlight-section" aria-labelledby="featured-heading">
          <h3 id="featured-heading">Featured Products</h3>
          <div className="highlight-strip">
            {featured.map((p) => (
              <div key={`feat-${p.id}`} className="highlight-card">
                <img src={p.image_url} alt={p.name} className="highlight-img" />
                <div className="highlight-title">{p.name}</div>
                <div className="highlight-meta">
                  <strong>₹{p.price}</strong> • ★ {p.rating} ({p.review_count})
                </div>
                <button type="button" className="btn-secondary" onClick={() => onAddToCart(p)}>
                  Add to Cart
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {bestsellers && bestsellers.length > 0 && (
        <div className="highlight-section" aria-labelledby="bestsellers-heading">
          <h3 id="bestsellers-heading">Best Sellers</h3>
          <div className="highlight-strip">
            {bestsellers.map((p) => (
              <div key={`best-${p.id}`} className="highlight-card">
                <img src={p.image_url} alt={p.name} className="highlight-img" />
                <div className="highlight-title">{p.name}</div>
                <div className="highlight-meta">
                  <strong>₹{p.price}</strong> • ★ {p.rating} ({p.review_count})
                </div>
                <button type="button" className="btn-secondary" onClick={() => onAddToCart(p)}>
                  Add to Cart
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {products.length === 0 ? (
        <p className="muted">No matching products found. Try another category, brand, or voice search.</p>
      ) : (
        <ol className="product-grid">
          {products.map((p, index) => {
            const isSelected = selectedProductId === p.id;
            return (
              <li key={p.id} className={`product-card ${isSelected ? 'selected' : ''}`}>
                <img src={p.image_url} alt={`${p.name} (${p.category})`} className="product-img" />
                <div className="product-info">
                  <h3>
                    {index + 1}. {p.name}
                  </h3>
                  <p className="product-meta">
                    <strong>₹{p.price}</strong> | ★ {p.rating} ({p.review_count} reviews)
                  </p>
                  <p className="muted">
                    {p.category} | {p.brand} | {p.stock > 0 ? `${p.stock} in stock` : 'Out of stock'}
                  </p>
                  <p className="muted">{p.description}</p>
                  <div className="product-actions">
                    <button type="button" className="btn-secondary" onClick={() => onAskDetails(index + 1)}>
                      Read Details
                    </button>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => onSelectProduct(index + 1)}
                      aria-pressed={isSelected}
                    >
                      {isSelected ? 'Selected' : `Select ${index + 1}`}
                    </button>
                    <button
                      type="button"
                      className="btn-primary"
                      disabled={p.stock <= 0}
                      onClick={() => onAddToCart(p)}
                    >
                      Add to Cart
                    </button>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      )}

      {hasMore && (
        <div className="load-more-wrap">
          <button type="button" className="btn-primary" onClick={onLoadMore}>
            Load More Products ({totalCount - products.length} remaining)
          </button>
        </div>
      )}
    </section>
  );
}
